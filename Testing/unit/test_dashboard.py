"""驗證 dashboard 副本選擇、讀取範圍與影片 HTTP Range。"""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.client import HTTPConnection

import dashboard
from dashboard import DashboardHandler, DashboardServer, Monitor
from dashboard_data import TaskIndex


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.runs = self.root / 'runs'
        self.runs.mkdir()
        self.index = TaskIndex([self.runs])
        self.task_id = 'a' * 32

    def test_prefer_migrated_result_and_reject_external_artifact(self):
        """同一 ID 優先使用遷入索引，禁止舊絕對路徑讀取範圍外檔案。"""
        log = self.runs / 'build.log'
        log.write_text('<script>alert(1)</script>', encoding='utf-8')
        outside = self.root / 'private.txt'
        outside.write_text('private')
        result = dict(task_id=self.task_id, status='failed', exit_code=1, log=str(log), artifact=str(outside))
        (self.runs / 'result.json').write_text(json.dumps({**result, 'status': 'succeeded'}))
        (self.runs / 'result.local.json').write_text(json.dumps(result))
        listing = self.index.scan()
        self.assertEqual(len(listing['tasks']), 1)
        task = listing['tasks'][0]
        self.assertEqual(task['status'], 'failed')
        self.assertEqual(task['copies'], 2)
        self.assertNotIn('artifact', task['files'])
        self.assertEqual(self.index.detail(self.task_id)['log'], '<script>alert(1)</script>')

    def test_invalid_json_does_not_hide_other_results(self):
        """寫入中或損壞紀錄只標記略過，不造成整頁失敗。"""
        (self.runs / 'result.json').write_text('{')
        self.assertEqual(self.index.scan()['invalid_records'], 1)

    def test_http_range_and_host_boundary(self):
        """影片支援片段與尾段讀取，外部 Host／Origin 與任意檔案路徑均拒絕。"""
        video = self.runs / 'clip.mp4'
        video.write_bytes(b'0123456789')
        (self.runs / 'result.json').write_text(json.dumps(dict(task_id=self.task_id, status='succeeded')))
        self.index.scan()
        server = DashboardServer(('127.0.0.1', 0), DashboardHandler)
        server.index, server.index_lock = self.index, threading.Lock()
        server.allowed_hosts = {f'127.0.0.1:{server.server_port}'}
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for headers, code, body in [({'Range': 'bytes=2-4'}, 206, b'234'),
                                         ({'Range': 'bytes=-3'}, 206, b'789'),
                                         ({'Range': 'bytes=20-'}, 416, None),
                                         ({'Host': 'evil.test'}, 403, None),
                                         ({'Origin': 'https://evil.test'}, 403, None)]:
                with self.subTest(headers=headers):
                    connection = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
                    connection.request('GET', f'/api/tasks/{self.task_id}/files/video', headers=headers)
                    response = connection.getresponse()
                    self.assertEqual(response.status, code)
                    content = response.read()
                    if body is not None:
                        self.assertEqual(content, body)
                    connection.close()
            connection = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            connection.request('GET', '/../../private.txt')
            self.assertEqual(connection.getresponse().status, 404)
            connection.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_token_is_generated_once_and_reused(self):
        """缺少 token 時產生一次並寫入檔案，之後沿用同一組。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard-token'
            with patch.object(dashboard.secrets, 'token_urlsafe', return_value='generated-token'):
                first = dashboard.load_or_create_token(path)
                second = dashboard.load_or_create_token(path)
            self.assertEqual(first, 'generated-token')
            self.assertEqual(second, 'generated-token')
            self.assertEqual(path.read_text(encoding='utf-8').strip(), 'generated-token')

    def test_existing_token_wins_without_regenerating(self):
        """已有 token 檔時直接沿用，不重新產生。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard-token'
            path.write_text('custom-token\n', encoding='utf-8')
            with patch.object(dashboard.secrets, 'token_urlsafe',
                              side_effect=AssertionError('不應重新產生')):
                token = dashboard.load_or_create_token(path)
        self.assertEqual(token, 'custom-token')

    def test_lan_requests_require_token_and_exchange_cookie(self):
        """非 loopback 需要 token；以 query 換 cookie 後才能讀取。"""
        server = DashboardServer(('127.0.0.1', 0), DashboardHandler)
        server.index, server.index_lock = self.index, threading.Lock()
        server.allowed_hosts = {f'127.0.0.1:{server.server_port}'}
        server.token = 'secret'
        server.trust_loopback = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(path, headers=None):
            connection = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
            connection.request('GET', path, headers=headers or {})
            response = connection.getresponse()
            body = response.read()
            result = response.status, dict(response.getheaders()), body
            connection.close()
            return result

        try:
            self.assertEqual(request('/')[0], 401)
            self.assertEqual(request('/?token=wrong')[0], 401)
            status, headers, _ = request('/?token=secret')
            self.assertEqual(status, 303)
            self.assertEqual(headers['Location'], '/')
            self.assertIn('obn_token=secret', headers['Set-Cookie'])
            status, _, body = request('/', {'Cookie': 'obn_token=secret'})
            self.assertEqual(status, 200)
            self.assertIn(b'OpenBuildNet', body)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

class MonitorTests(unittest.TestCase):
    """驗證 worker 取樣狀態能區分排程、取樣中與連續失敗。"""

    def test_success_records_next_sample_and_clears_failures(self):
        """成功取樣會更新最後有效時間、排定下次取樣並歸零失敗次數。"""
        monitor = Monitor(['build-arch'])
        with patch.object(dashboard, 'peer_diagnostics', return_value={'admission': {'accepting': True}}):
            monitor.check_peer('build-arch')
        status = monitor.read()
        peer = status['peers']['build-arch']
        self.assertEqual(status['sample_seconds'], dashboard.SAMPLE_SECONDS)
        self.assertEqual(peer['state'], 'online')
        self.assertFalse(peer['checking'])
        self.assertEqual(peer['failures'], 0)
        self.assertIsNone(peer['error'])
        self.assertIsNotNone(peer['last_success'])
        checked = datetime.fromisoformat(peer['checked_at'])
        due = datetime.fromisoformat(peer['next_check_at'])
        self.assertEqual((due - checked).total_seconds(), dashboard.SAMPLE_SECONDS)

    def test_failure_keeps_last_success_and_counts_consecutive_failures(self):
        """取樣失敗保留最後有效讀值，並累計連續失敗次數。"""
        monitor = Monitor(['build-arch'])
        with patch.object(dashboard, 'peer_diagnostics', return_value={'admission': {'accepting': True}}):
            monitor.check_peer('build-arch')
        last_success = monitor.read()['peers']['build-arch']['last_success']
        with patch.object(dashboard, 'peer_diagnostics', side_effect=OSError('offline')):
            monitor.check_peer('build-arch')
            monitor.check_peer('build-arch')
        peer = monitor.read()['peers']['build-arch']
        self.assertEqual(peer['state'], 'unknown')
        self.assertEqual(peer['failures'], 2)
        self.assertEqual(peer['last_success'], last_success)
        self.assertIn('OSError', peer['error'])
        self.assertFalse(peer['checking'])
        json.dumps(peer)  # 快照必須可直接序列化，不夾帶 monotonic 內部值。

    def test_server_info_records_process_port_and_versions(self):
        """dashboard 快照要能回答 PID、啟動時間、連接埠與版本。"""
        monitor = Monitor([], port=18620)
        server = monitor.read()['server']
        self.assertEqual(server['pid'], os.getpid())
        self.assertEqual(server['port'], 18620)
        self.assertEqual(server['python'], sys.version.split()[0])
        self.assertTrue(server['script'].endswith('dashboard.py'))
        self.assertEqual(server['version_at_start'], server['version_on_disk'])
        self.assertEqual(server['host'], '127.0.0.1')
        self.assertFalse(server['lan'])
        self.assertEqual(set(server), set(dashboard.ServerInfo.__annotations__))

    def test_checking_is_visible_during_sampling(self):
        """慢查詢期間對外可見取樣中，完成後才回報結果。"""
        monitor = Monitor(['build-arch'])
        observed = []

        def diagnostics(peer):
            observed.append(monitor.read()['peers'][peer]['checking'])
            return {'admission': {'accepting': True}}

        with patch.object(dashboard, 'peer_diagnostics', side_effect=diagnostics):
            monitor.check_peer('build-arch')
        self.assertEqual(observed, [True])
        self.assertFalse(monitor.read()['peers']['build-arch']['checking'])
