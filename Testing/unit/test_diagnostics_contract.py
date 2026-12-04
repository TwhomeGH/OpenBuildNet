"""確認 diagnostics 回覆與生成的欄位契約一致。"""
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import openbuildnet
import openbuildnet_peer as peer


class DiagnosticsContractTests(unittest.TestCase):
    def test_reply_keys_are_declared_in_diagnostics_reply(self):
        """回覆的每個鍵都必須在 DiagnosticsReply 宣告，新增欄位時同步更新文件。"""
        with tempfile.TemporaryDirectory() as temporary:
            with (
                patch.object(openbuildnet, 'STATE', Path(temporary)),
                patch.object(peer, '_measure_resources', return_value=None),
                patch.object(openbuildnet, 'docker', return_value=SimpleNamespace(stdout='linux/amd64')),
            ):
                reply = peer._receive({'operation': 'diagnostics'})
        self.assertEqual(set(reply), set(peer.DiagnosticsReply.__annotations__))
        self.assertEqual(set(reply['admission']), set(peer.Admission.__annotations__))
        self.assertEqual(set(reply['workspace_policy']), set(peer.WorkspacePolicy.__annotations__))
        self.assertEqual(set(reply['worker_version']), set(peer.WorkerVersion.__annotations__))
        self.assertEqual(set(reply['runtime']), set(peer.RuntimeInfo.__annotations__))
        self.assertEqual(set(reply['monitor_service']), set(peer.MonitorService.__annotations__))
        self.assertEqual(reply['protocol_version'], 1)
        self.assertIsInstance(reply['features'], list)
        json.dumps(reply)

    def test_capabilities_reports_version_without_resources(self):
        """capabilities 較便宜，仍需回報版本供 status 比對。"""
        with tempfile.TemporaryDirectory() as temporary:
            with (
                patch.object(openbuildnet, 'STATE', Path(temporary)),
                patch.object(openbuildnet, 'docker', return_value=SimpleNamespace(stdout='linux/amd64')),
            ):
                reply = peer._receive({'operation': 'capabilities'})
        self.assertEqual(set(reply['worker_version']), set(peer.WorkerVersion.__annotations__))
        self.assertNotIn('resources', reply)

    def test_monitor_service_reads_unix_timestamp(self):
        """systemd 的 @unix 時間轉成 UTC ISO，PID 與狀態一併回報。"""
        output = 'ActiveState=active\nMainPID=4242\nActiveEnterTimestamp=@1764763718\n'
        with patch.object(peer.subprocess, 'run', return_value=SimpleNamespace(stdout=output)):
            service = peer._monitor_service()
        self.assertEqual(service['state'], 'active')
        self.assertEqual(service['pid'], 4242)
        self.assertTrue(service['since'].endswith('+00:00'))
        datetime.fromisoformat(service['since'])

    def test_monitor_service_unknown_without_systemctl(self):
        """systemctl 不可用時回報 unknown，不讓診斷失敗。"""
        with patch.object(peer.subprocess, 'run', side_effect=OSError('missing')):
            service = peer._monitor_service()
        self.assertEqual(service, {'state': 'unknown', 'pid': None, 'since': None})

    def test_active_task_documents_cleanup_field(self):
        """cleanup_error 只在清理失敗時出現，仍是契約的一部分。"""
        self.assertIn('cleanup_error', peer.ActiveTask.__annotations__)
        self.assertIn('task_id', peer.ActiveTask.__annotations__)
