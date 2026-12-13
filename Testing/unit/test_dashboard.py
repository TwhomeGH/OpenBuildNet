"""驗證 dashboard 副本選擇、讀取範圍與影片 HTTP Range。"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from http.client import HTTPConnection

import dashboard
from dashboard import AuditLog, DashboardHandler, DashboardServer, Monitor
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

    def test_module_static_route_and_traversal(self):
        """只放行 web/js 下的 .js；模組需以 JavaScript MIME 回傳。"""
        server = self.start_token_server(managed=False, trust_loopback=True)
        status, headers, body = self.request(server, 'GET', '/js/format.js')
        self.assertEqual(status, 200)
        self.assertIn('javascript', headers['Content-Type'])
        self.assertIn(b'export', body)
        self.assertEqual(self.request(server, 'GET', '/app.js')[0], 200)
        for path in ('/js/missing.js', '/js/../app.js', '/js/%2e%2e/app.js', '/js/format.txt'):
            with self.subTest(path=path):
                self.assertEqual(self.request(server, 'GET', path)[0], 404)

    def test_module_route_requires_lan_token(self):
        """模組路由沿用同一授權邊界，LAN 來源沒有 cookie 不可讀取。"""
        server = self.start_token_server(managed=True, trust_loopback=False)
        self.assertEqual(self.request(server, 'GET', '/js/format.js')[0], 401)
        status, _, body = self.request(
            server, 'GET', '/js/format.js', {'Cookie': 'obn_token=secret'})
        self.assertEqual(status, 200)
        self.assertIn(b'export', body)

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

    def test_load_peers_reads_config_and_missing_is_empty(self):
        """設定檔 peers 決定節點；缺少檔案時回空清單。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard.toml'
            path.write_text('peers = ["a", "b"]\n', encoding='utf-8')
            self.assertEqual(dashboard.load_peers(path), ['a', 'b'])
            self.assertEqual(dashboard.load_peers(Path(temporary) / 'missing.toml'), [])

    def test_load_peers_rejects_invalid_shape(self):
        """peers 型別錯誤時明確失敗，不把它當成空清單。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard.toml'
            path.write_text('peers = "a"\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                dashboard.load_peers(path)

    def test_resolve_peers_has_explicit_precedence(self):
        """--no-peers 與 --peer 的優先序明確，不隱性合併設定檔。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard.toml'
            path.write_text('peers = ["from-config"]\n', encoding='utf-8')
            self.assertEqual(dashboard.resolve_peers(None, False, path)[0], ['from-config'])
            self.assertEqual(dashboard.resolve_peers(['from-cli'], False, path)[0], ['from-cli'])
            self.assertEqual(dashboard.resolve_peers(None, True, path)[0], [])

    def test_maintenance_overrides_roundtrip_and_merge(self):
        """Web override 可持久化，且 false 可覆寫設定檔的維護預設。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'peer-maintenance.json'
            until = datetime(2026, 12, 9, 18, 0, tzinfo=timezone.utc)
            dashboard.write_maintenance_overrides(
                {'build-arch': {'enabled': True, 'until': until}}, path)
            loaded = dashboard.load_maintenance_overrides(path)
            self.assertTrue(loaded['build-arch']['enabled'])
            self.assertEqual(loaded['build-arch']['until'], until)
            config = {'build-arch': None, 'other': None}
            self.assertEqual(dashboard.merge_maintenance(config, loaded),
                             {'build-arch': until, 'other': None})
            dashboard.write_maintenance_overrides(
                {'build-arch': {'enabled': False, 'until': None}}, path)
            loaded = dashboard.load_maintenance_overrides(path)
            self.assertEqual(dashboard.merge_maintenance(config, loaded), {'other': None})

    def test_maintenance_endpoint_updates_state_and_runtime_file(self):
        """已授權來源可切換維護；立即更新狀態並寫入 override。"""
        with tempfile.TemporaryDirectory() as temporary:
            server = self.start_token_server(managed=False, trust_loopback=True)
            server.monitor = Monitor(['build-arch'])
            server.maintenance_file = Path(temporary) / 'peer-maintenance.json'
            body = json.dumps({'peer': 'build-arch', 'enabled': True}).encode('utf-8')
            status, _, response = self.request(
                server, 'POST', '/api/maintenance',
                {'Content-Type': 'application/json'}, body)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(response)['peer']['state'], 'maintenance')
            self.assertEqual(server.monitor.read()['peers']['build-arch']['state'], 'maintenance')
            self.assertEqual(json.loads(server.maintenance_file.read_text(encoding='utf-8')),
                             {'build-arch': {'enabled': True, 'until': None}})

            body = json.dumps({'peer': 'build-arch', 'enabled': False}).encode('utf-8')
            status, _, response = self.request(
                server, 'POST', '/api/maintenance',
                {'Content-Type': 'application/json'}, body)
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(response)['peer']['state'], 'pending')
            self.assertFalse(server.monitor.maintenance_active('build-arch'))

    def test_maintenance_endpoint_rejects_unauthorized_cross_origin_and_bad_peer(self):
        """維護端點沿用授權與 Origin 邊界，並拒絕未設定節點。"""
        with tempfile.TemporaryDirectory() as temporary:
            server = self.start_token_server(managed=False, trust_loopback=False)
            server.monitor = Monitor(['build-arch'])
            server.maintenance_file = Path(temporary) / 'peer-maintenance.json'
            body = json.dumps({'peer': 'build-arch', 'enabled': True}).encode('utf-8')
            self.assertEqual(self.request(
                server, 'POST', '/api/maintenance', {'Content-Type': 'application/json'}, body)[0], 401)
            status = self.request(
                server, 'POST', '/api/maintenance',
                {'Cookie': 'obn_token=secret', 'Origin': 'https://evil.test',
                 'Content-Type': 'application/json'}, body)[0]
            self.assertEqual(status, 403)
            status = self.request(
                server, 'POST', '/api/maintenance',
                {'Cookie': 'obn_token=secret', 'Content-Type': 'application/json'},
                json.dumps({'peer': 'missing', 'enabled': True}).encode('utf-8'))[0]
            self.assertEqual(status, 400)
            past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
            status = self.request(
                server, 'POST', '/api/maintenance',
                {'Cookie': 'obn_token=secret', 'Content-Type': 'application/json'},
                json.dumps({'peer': 'build-arch', 'enabled': True, 'until': past}).encode('utf-8'))[0]
            self.assertEqual(status, 400)

    def test_write_token_replaces_file_atomically(self):
        """重新產生時以完整內容替換檔案，不留下半寫入狀態。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard-token'
            dashboard.write_token('first', path)
            dashboard.write_token('second', path)
            self.assertEqual(path.read_text(encoding='utf-8').strip(), 'second')

    def test_audit_log_rotates_filters_logins_and_drops_query(self):
        """安全日誌按大小輪替、只取登入事件，且不保存 query 中的 token。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'audit.ndjson'
            audit = AuditLog(path, max_bytes=10000, backups=2)
            audit.record('login', 'failure', '192.0.2.1', path='/login?token=secret',
                         detail='invalid_token')
            audit.record('unauthorized', 'failure', '192.0.2.2', path='/api/status')
            audit.record('login', 'success', '192.0.2.3', path='/login', detail='form')
            records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(records), 3)
            self.assertEqual(records[0]['path'], '/login')
            self.assertNotIn('secret', path.read_text(encoding='utf-8'))
            self.assertEqual([item['source_ip'] for item in audit.recent_logins(5)],
                             ['192.0.2.3', '192.0.2.1'])

            small = AuditLog(Path(temporary) / 'rotating.ndjson', max_bytes=120, backups=2)
            for index in range(5):
                small.record('login', 'success', f'192.0.2.{index}', path='/login')
            self.assertTrue(small.path.exists())
            self.assertTrue(small.path.with_name('rotating.ndjson.1').exists())
            self.assertLessEqual(len(small.recent_logins(10)), 10)

    def test_handler_records_login_events_with_source(self):
        """登入成功與失敗都寫入來源位址，且不把 token 寫進日誌。"""
        with tempfile.TemporaryDirectory() as temporary:
            audit = AuditLog(Path(temporary) / 'audit.ndjson')
            server = self.start_token_server()
            server.audit = audit
            self.request(server, 'POST', '/login',
                         {'Content-Type': 'application/x-www-form-urlencoded'}, b'token=wrong')
            self.request(server, 'POST', '/login',
                         {'Content-Type': 'application/x-www-form-urlencoded'}, b'token=secret')
            recent = audit.recent_logins(5)
            self.assertEqual([item['outcome'] for item in recent], ['success', 'failure'])
            self.assertTrue(all(item['source_ip'] == '127.0.0.1' for item in recent))
            self.assertNotIn('secret', (Path(temporary) / 'audit.ndjson').read_text(encoding='utf-8'))

    def start_token_server(self, managed=True, trust_loopback=False):
        """建立只測 token 路徑的伺服器，避免啟動 SSH 或本機取樣。"""
        server = DashboardServer(('127.0.0.1', 0), DashboardHandler)
        server.index, server.index_lock = self.index, threading.Lock()
        server.allowed_hosts = {f'127.0.0.1:{server.server_port}'}
        server.token = 'secret'
        server.token_managed = managed
        server.lan = True
        server.base_url = f'http://127.0.0.1:{server.server_port}'
        server.lan_url = f'{server.base_url}/?token=secret'
        server.token_lock = threading.Lock()
        server.trust_loopback = trust_loopback
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        return server

    def request(self, server, method, path, headers=None, body=None):
        """送出一次請求並回傳狀態、標頭與內容。"""
        connection = HTTPConnection('127.0.0.1', server.server_port, timeout=5)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        body = response.read()
        result = response.status, dict(response.getheaders()), body
        connection.close()
        return result

    def test_worker_history_endpoint_caches_and_reports_errors(self):
        """history 端點只查已設定 peer，成功結果快取並回傳格式錯誤。"""
        server = self.start_token_server(managed=False, trust_loopback=True)
        server.monitor = SimpleNamespace(peers=['build-arch'])
        payload = {'schema': dashboard.HISTORY_SCHEMA, 'total': 1, 'items': []}
        with patch.object(dashboard, 'peer_history', return_value=payload) as fetch:
            status, _, body = self.request(server, 'GET', '/api/peers/build-arch/history?limit=5')
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), payload)
            self.request(server, 'GET', '/api/peers/build-arch/history?limit=5')
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(self.request(server, 'GET', '/api/peers/other/history')[0], 404)
        self.assertEqual(self.request(server, 'GET', '/api/peers/build-arch/history?limit=0')[0], 400)

        server.history_cache.clear()
        with patch.object(dashboard, 'peer_history', side_effect=ValueError('old worker')):
            status, _, body = self.request(server, 'GET', '/api/peers/build-arch/history')
        self.assertEqual(status, 502)
        self.assertIn('history', json.loads(body)['error'])


        server = self.start_token_server()
        server.previews.directory = self.root / 'previews'
        url = '/api/build-previews'
        headers = {'Content-Type': 'application/json'}
        auth = {**headers, 'Authorization': 'Bearer secret'}
        self.assertEqual(self.request(server, 'GET', url)[0], 401)
        self.assertEqual(self.request(server, 'POST', url+'/pair', headers, '{}')[0], 401)

        def pair():
            status, _, data = self.request(server, 'POST', url+'/pair', auth, '{}')
            self.assertEqual(status, 200)
            return {**headers, 'X-Preview-Code': json.loads(data)['code']}

        evidence = dashboard.ROOT / 'examples/ipad-build-service/evidence/1CF5419D-B8BE-478F-9901-3D42DE3FA15F.json'
        report = json.loads(evidence.read_bytes())
        ws = report['workspace']
        payload = dict(schema='openbuildnet.ipad-preview.v1', run_id=report['run_id'],
                       selection=ws['selections'][2], depends_on=ws['actual'])
        body = json.dumps(payload)
        expired = pair()
        server.previews.deadline = 0
        self.assertEqual(self.request(server, 'POST', url, expired, body)[0], 403)
        code = pair()
        self.assertEqual(self.request(server, 'POST', url, auth, body)[0], 403)
        self.assertEqual(self.request(server, 'POST', url, code, ' ' * 4097)[0], 413)
        for bad in [dict(payload, command=['test']), dict(payload, depends_on={}),
                    dict(payload, selection=dict(payload['selection'], actual=['App']))]:
            self.assertEqual(self.request(server, 'POST', url, code, json.dumps(bad))[0], 422)
        self.assertFalse(server.previews.directory.exists())
        status, _, data = self.request(server, 'POST', url, code, body)
        self.assertEqual(status, 200)
        receipt = json.loads(data)
        self.assertEqual(receipt['layers'], [['Core'], ['App', 'CoreTests']])
        self.assertFalse(receipt['dispatchable'])
        self.assertEqual(self.request(server, 'POST', url, code, body)[0], 403)
        self.assertEqual(json.loads(self.request(server, 'POST', url, pair(), body)[2]), receipt)
        self.assertEqual(json.loads(self.request(server, 'GET', url, auth)[2])['items'], [receipt])

        def development_code():
            status, _, response = self.request(server, 'POST', url+'/pair', auth, '{"mode":"development"}')
            self.assertEqual(status, 200)
            return {**headers, 'X-Preview-Code': json.loads(response)['code'], 'X-Preview-Session-Support': '1'}

        first = development_code()
        grant = json.loads(self.request(server, 'POST', url, first, body)[2])['preview_session']
        self.assertEqual(self.request(server, 'POST', url, first, body)[0], 403)
        self.assertFalse(server.previews.authorized(grant, '192.168.0.20'))
        active = {**first, 'X-Preview-Code': grant}
        app = dict(payload, selection=ws['selections'][0], depends_on={'App': ['Core'], 'Core': []})
        status, _, second = self.request(server, 'POST', url, active, json.dumps(app))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(second)['case'], 'App')
        listing = self.request(server, 'GET', url, auth)[2]
        self.assertGreater(json.loads(listing)['session_seconds'], 3500)
        self.assertNotIn(grant.encode(), listing + second)
        self.assertEqual(self.request(server, 'POST', url+'/pair', auth, '{"mode":"revoke"}')[0], 200)
        self.assertEqual(self.request(server, 'POST', url, active, body)[0], 403)
        token = json.loads(self.request(server, 'POST', url, development_code(), body)[2])['preview_session']
        server.previews.deadline = 0
        self.assertEqual(self.request(server, 'POST', url, {**active, 'X-Preview-Code': token}, body)[0], 403)

    def test_rotation_invalidates_old_cookie_and_sets_new_one(self):
        """輪替後舊 cookie 立即失效，呼叫端取得新 cookie 與新網址。"""
        server = self.start_token_server()
        self.assertEqual(self.request(server, 'POST', '/api/token/rotate')[0], 401)
        with (
            patch.object(dashboard, 'write_token') as write,
            patch.object(dashboard.secrets, 'token_urlsafe', return_value='rotated'),
        ):
            status, headers, body = self.request(
                server, 'POST', '/api/token/rotate', {'Cookie': 'obn_token=secret'})
        write.assert_called_once_with('rotated')
        self.assertEqual(status, 200)
        self.assertIn('obn_token=rotated', headers['Set-Cookie'])
        self.assertIn('Max-Age=31536000', headers['Set-Cookie'])
        self.assertEqual(json.loads(body)['url'], f'{server.base_url}/?token=rotated')
        self.assertEqual(server.token, 'rotated')
        status, _, body = self.request(server, 'GET', '/', {'Cookie': 'obn_token=secret'})
        self.assertEqual(status, 200)
        self.assertIn(b'action="/login"', body)
        self.assertEqual(self.request(server, 'GET', '/', {'Cookie': 'obn_token=rotated'})[0], 200)
        self.assertEqual(
            self.request(server, 'POST', '/api/token/rotate', {'Cookie': 'obn_token=secret'})[0], 401)

    def test_rotation_failure_keeps_old_token(self):
        """寫檔失敗時回 500，舊 token 繼續有效。"""
        server = self.start_token_server()
        with patch.object(dashboard, 'write_token', side_effect=OSError('disk full')):
            status, _, _ = self.request(
                server, 'POST', '/api/token/rotate', {'Cookie': 'obn_token=secret'})
        self.assertEqual(status, 500)
        self.assertEqual(server.token, 'secret')
        self.assertEqual(self.request(server, 'GET', '/', {'Cookie': 'obn_token=secret'})[0], 200)

    def test_rotation_rejects_explicit_token(self):
        """以 --token／環境變數提供時，頁面不可重新產生。"""
        server = self.start_token_server(managed=False, trust_loopback=True)
        status, _, _ = self.request(server, 'POST', '/api/token/rotate')
        self.assertEqual(status, 409)
        self.assertEqual(server.token, 'secret')

    def test_status_exposes_lan_url_only_to_loopback(self):
        """LAN 網址仍只回 loopback；最近登入則給所有已授權來源。"""
        server = self.start_token_server(managed=True, trust_loopback=True)
        with tempfile.TemporaryDirectory() as temporary:
            audit = AuditLog(Path(temporary) / 'audit.ndjson')
            audit.record('login', 'success', '192.0.2.9', path='/login')
            server.audit = audit
            server.monitor = SimpleNamespace(read=lambda: {'server': {'pid': 1}, 'peers': {}})
            status, _, body = self.request(server, 'GET', '/api/status')
            self.assertEqual(status, 200)
            payload = json.loads(body)['server']
            self.assertEqual(payload['lan_url'], server.lan_url)
            self.assertTrue(payload['token_managed'])
            self.assertEqual(payload['recent_logins'][0]['source_ip'], '192.0.2.9')
            server.trust_loopback = False
            status, _, body = self.request(
                server, 'GET', '/api/status', {'Cookie': 'obn_token=secret'})
            self.assertEqual(status, 200)
            payload = json.loads(body)['server']
            self.assertIsNone(payload['lan_url'])
            self.assertFalse(payload['token_managed'])
            self.assertEqual(payload['recent_logins'][0]['source_ip'], '192.0.2.9')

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
            status, headers, body = request('/')
            self.assertEqual(status, 200)
            self.assertIn(b'action="/login"', body)
            self.assertNotIn('Set-Cookie', headers)
            self.assertEqual(request('/login')[0], 200)
            self.assertEqual(request('/api/status')[0], 401)
            self.assertEqual(request('/?token=wrong')[0], 200)
            status, headers, _ = request('/?token=secret')
            self.assertEqual(status, 303)
            self.assertEqual(headers['Location'], '/?login=1')
            self.assertIn('obn_token=secret', headers['Set-Cookie'])
            self.assertIn('Max-Age=31536000', headers['Set-Cookie'])
            status, headers, body = request('/', {'Cookie': 'obn_token=secret'})
            self.assertEqual(status, 200)
            self.assertIn(b'OpenBuildNet', body)
            self.assertIn('SameSite=Lax', headers['Set-Cookie'])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_favicon_is_not_logged_as_unauthorized(self):
        """瀏覽器自動請求 favicon 不應污染安全事件日誌。"""
        with tempfile.TemporaryDirectory() as temporary:
            audit = AuditLog(Path(temporary) / 'audit.ndjson')
            server = self.start_token_server()
            server.audit = audit
            self.assertEqual(self.request(server, 'GET', '/favicon.ico')[0], 204)
            self.assertFalse((Path(temporary) / 'audit.ndjson').exists())

    def test_login_form_recovers_persistent_cookie(self):
        """cookie 遺失時可由 /login 重新輸入 token，並取得持久 cookie。"""
        server = self.start_token_server()
        status, headers, body = self.request(server, 'GET', '/')
        self.assertEqual(status, 200)
        self.assertIn(b'action="/login"', body)
        status, headers, body = self.request(
            server,
            'POST',
            '/login',
            {'Content-Type': 'application/x-www-form-urlencoded', 'Origin': 'null'},
            b'token=secret',
        )
        self.assertEqual(status, 303)
        self.assertEqual(headers['Location'], '/?login=1')
        self.assertIn('obn_token=secret', headers['Set-Cookie'])
        self.assertIn('Max-Age=31536000', headers['Set-Cookie'])
        self.assertIn('expires=', headers['Set-Cookie'])
        self.assertIn('Priority=High', headers['Set-Cookie'])
        self.assertEqual(self.request(server, 'GET', '/', {'Cookie': 'obn_token=secret'})[0], 200)
        status, headers, body = self.request(
            server,
            'POST',
            '/login',
            {'Content-Type': 'application/x-www-form-urlencoded'},
            b'token=wrong',
        )
        self.assertEqual(status, 200)
        self.assertNotIn('Set-Cookie', headers)
        self.assertIn(b'token', body)
        self.assertIn('token 不正確'.encode('utf-8'), body)
        status, _, body = self.request(server, 'GET', '/?login=1')
        self.assertEqual(status, 200)
        self.assertIn('沒有保留 cookie'.encode('utf-8'), body)

class MonitorTests(unittest.TestCase):
    """驗證 worker 取樣狀態能區分排程、取樣中與連續失敗。"""

    def test_slow_peer_does_not_block_other_checks(self):
        """一個慢節點不會阻塞其他節點的取樣。"""
        monitor = Monitor(['slow', 'fast'])
        slow_started = threading.Event()
        fast_done = threading.Event()
        release_slow = threading.Event()

        def check(peer):
            if peer == 'slow':
                slow_started.set()
                release_slow.wait(2)
            else:
                fast_done.set()

        try:
            with patch.object(monitor, 'check_peer', side_effect=check):
                self.assertEqual(monitor.submit_checks(), 2)
                self.assertTrue(slow_started.wait(1))
                self.assertTrue(fast_done.wait(1))
                self.assertEqual(monitor.submit_checks(), 0)
        finally:
            release_slow.set()
        deadline = time.monotonic() + 2
        while monitor.active and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(monitor.active, set())

    def test_success_records_next_sample_and_clears_failures(self):
        """成功取樣會更新最後有效時間、排定下次取樣並歸零失敗次數。"""
        monitor = Monitor(['build-arch'])
        with patch.object(dashboard, 'peer_diagnostics', return_value={'admission': {'accepting': True}}):
            monitor.check_peer('build-arch')
        status = monitor.read()
        peer = status['peers']['build-arch']
        self.assertEqual(status['sample_seconds'], dashboard.SAMPLE_SECONDS)
        self.assertEqual(status['server']['protocol_version'], dashboard.PROTOCOL_VERSION)
        self.assertTrue(status['server']['features'])
        self.assertEqual(peer['state'], 'online')
        self.assertFalse(peer['checking'])
        self.assertEqual(peer['failures'], 0)
        self.assertIsNone(peer['error'])
        self.assertIsNotNone(peer['last_success'])
        checked = datetime.fromisoformat(peer['checked_at'])
        due = datetime.fromisoformat(peer['next_check_at'])
        self.assertAlmostEqual(
            (due - checked).total_seconds(), dashboard.SAMPLE_SECONDS, places=2)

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
        checked = datetime.fromisoformat(peer['checked_at'])
        due = datetime.fromisoformat(peer['next_check_at'])
        self.assertGreaterEqual((due - checked).total_seconds(), dashboard.retry_delay(2) - 1)
        json.dumps(peer)  # 快照必須可直接序列化，不夾帶 monotonic 內部值。

    def test_failure_backoff_grows_and_caps(self):
        """連續失敗依 30、60、120、240、300 秒退避，之後維持上限。"""
        self.assertEqual([dashboard.retry_delay(n) for n in range(1, 8)],
                         [30, 60, 120, 240, 300, 300, 300])
        monitor = Monitor(['build-arch'])
        with patch.object(dashboard, 'peer_diagnostics', side_effect=OSError('offline')):
            for expected in (30, 60, 120, 240, 300, 300):
                monitor.check_peer('build-arch')
                peer = monitor.read()['peers']['build-arch']
                checked = datetime.fromisoformat(peer['checked_at'])
                due = datetime.fromisoformat(peer['next_check_at'])
                self.assertGreaterEqual((due - checked).total_seconds(), expected - 1)
        self.assertEqual(peer['failures'], 6)

    def test_maintenance_skips_probe_and_expires(self):
        """維護中的節點不探測、不計失敗；到期後恢復排程。"""
        monitor = Monitor(['build-arch'], maintenance={'build-arch': None})
        peer = monitor.read()['peers']['build-arch']
        self.assertEqual(peer['state'], 'maintenance')
        self.assertEqual(peer['failures'], 0)
        self.assertIsNone(peer['next_check_at'])
        with patch.object(dashboard, 'peer_diagnostics') as probe:
            self.assertEqual(monitor.submit_checks(), 0)
            monitor.check_peer('build-arch')
        probe.assert_not_called()

        past = datetime.now(timezone.utc) - timedelta(seconds=1)
        monitor.maintenance['build-arch'] = past
        monitor.apply_maintenance()
        peer = monitor.read()['peers']['build-arch']
        self.assertEqual(peer['state'], 'pending')
        self.assertIsNone(peer['maintenance_until'])

    def test_probe_errors_are_described_without_command_lines(self):
        """逾時、SSH exit code 與格式錯誤轉成可操作的原因。"""
        self.assertIn('逾時', dashboard.describe_probe_error(
            dashboard.subprocess.TimeoutExpired(['ssh'], 12)))
        self.assertIn('exit 255', dashboard.describe_probe_error(
            dashboard.subprocess.CalledProcessError(255, ['ssh', 'secret-host'])))
        self.assertIn('格式', dashboard.describe_probe_error(ValueError('bad json')))
        self.assertNotIn('secret-host', dashboard.describe_probe_error(
            dashboard.subprocess.CalledProcessError(255, ['ssh', 'secret-host'])))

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
