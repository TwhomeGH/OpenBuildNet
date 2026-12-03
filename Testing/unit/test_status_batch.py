"""驗證批次 status 查詢、單節點失敗隔離與 CLI 輸出。"""
from contextlib import redirect_stdout
import io
import json
import sys
import unittest
from unittest.mock import patch

import openbuildnet_peer as peer

LOCAL = {
    'commit': 'a' * 40, 'dirty': False, 'built_at': None, 'source': 'git',
    'release_id': None, 'content_sha256': None,
    'protocol_version': 1, 'features': ['capabilities', 'diagnostics'],
}
REMOTE = {
    'commit': 'a' * 40, 'dirty': False,
    'built_at': '2026-12-03T12:00:00+00:00', 'source': 'bundle',
    'release_id': 'a' * 12 + '-' + 'b' * 12, 'content_sha256': 'b' * 64,
    'protocol_version': 1, 'features': ['capabilities', 'diagnostics'],
}


class StatusBatchTests(unittest.TestCase):
    def test_status_rows_continues_after_query_failure(self):
        """一個節點 SSH 失敗時仍保留其他節點結果並標示失敗。"""
        def exchange(name, request):
            if name == 'b':
                raise OSError('down')
            return {'worker_version': REMOTE}

        with (
            patch.object(peer, '_exchange', side_effect=exchange),
            patch.object(peer, 'read_version', return_value=LOCAL),
        ):
            local, rows = peer.status_rows(['a', 'b'])
        self.assertEqual(local, LOCAL)
        self.assertTrue(rows[0]['consistent'])
        self.assertFalse(rows[1]['consistent'])
        self.assertEqual(rows[1]['error'], 'OSError')
        self.assertIn('down', rows[1]['message'])

    def test_status_table_lists_nodes_and_messages(self):
        """表格包含每個節點、結果與說明。"""
        output = io.StringIO()
        with redirect_stdout(output):
            peer.print_status_table(LOCAL, [
                {'peer': 'a', 'worker': REMOTE, 'consistent': True,
                 'message': '版本一致。', 'error': None},
                {'peer': 'b', 'worker': None, 'consistent': False,
                 'message': '查詢失敗：down', 'error': 'OSError'},
            ])
        text = output.getvalue()
        self.assertIn('本機', text)
        self.assertIn('a', text)
        self.assertIn('OK', text)
        self.assertIn('FAIL', text)
        self.assertIn('版本一致。', text)
        self.assertIn('查詢失敗：down', text)

    def test_status_all_cli_returns_zero_when_consistent(self):
        """status --all 讀取設定節點並回傳可用退出碼。"""
        output = io.StringIO()
        with (
            patch.object(peer.nodes_config, 'load_peers', return_value=['a']),
            patch.object(peer, '_exchange', return_value={'worker_version': REMOTE}),
            patch.object(peer, 'read_version', return_value=LOCAL),
            patch.object(sys, 'argv', ['openbuildnet_peer.py', 'status', '--all']),
            redirect_stdout(output),
        ):
            code = peer.main()
        self.assertEqual(code, 0)
        self.assertIn('a', output.getvalue())

    def test_status_all_cli_returns_one_when_mismatched(self):
        """批次中有版本不一致時退出碼為 1。"""
        output = io.StringIO()
        remote = {**REMOTE, 'commit': 'c' * 40,
                  'release_id': 'c' * 12 + '-' + 'b' * 12}
        with (
            patch.object(peer.nodes_config, 'load_peers', return_value=['a']),
            patch.object(peer, '_exchange', return_value={'worker_version': remote}),
            patch.object(peer, 'read_version', return_value=LOCAL),
            patch.object(sys, 'argv', ['openbuildnet_peer.py', 'status', '--all', '--json']),
            redirect_stdout(output),
        ):
            code = peer.main()
        self.assertEqual(code, 1)
        payload = json.loads(output.getvalue())
        self.assertFalse(payload['nodes'][0]['consistent'])


if __name__ == '__main__':
    unittest.main()
