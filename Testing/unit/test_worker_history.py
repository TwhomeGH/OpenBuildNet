"""驗證 worker 派工歷史的欄位、回填、裁切與 history 操作。"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import openbuildnet
import openbuildnet_peer as peer
import worker_history


class WorkerHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.state = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def make_result(self, task_id, *, status='succeeded', duration: float | None = 1.5,
                    input_bytes=10, artifact_bytes=0, log_bytes=0, started=None, error=None):
        """建立一個可被歷史回填或記錄的任務目錄。"""
        directory = self.state / task_id
        directory.mkdir()
        log = directory / 'build.log'
        log.write_bytes(b'x' * log_bytes)
        artifact = directory / 'artifacts' / 'result.txt'
        artifact.parent.mkdir()
        artifact.write_bytes(b'y' * artifact_bytes)
        result = {
            'task_id': task_id,
            'status': status,
            'started_at': started or datetime.now(timezone.utc).isoformat(),
            'ended_at': datetime.now(timezone.utc).isoformat(),
            'elapsed_seconds': duration,
            'input_bytes': input_bytes,
            'artifact': str(artifact),
            'log': str(log),
            'error': error,
        }
        (directory / 'result.json').write_text(json.dumps(result), encoding='utf-8')
        return result

    def test_record_backfills_legacy_and_counts_bytes(self):
        """首次寫入時回填舊任務，legacy 缺少的耗時不計入百分位。"""
        legacy = self.make_result('a' * 32, status='failed', duration=None)
        legacy['elapsed_seconds'] = None
        legacy['input_bytes'] = None
        (self.state / ('a' * 32) / 'result.json').write_text(
            json.dumps(legacy), encoding='utf-8')
        result = self.make_result('b' * 32, input_bytes=10,
                                  artifact_bytes=7, log_bytes=3)
        worker_history.record(self.state, result)
        summary = worker_history.summary(self.state, limit=10)
        self.assertEqual(summary['schema'], worker_history.SCHEMA)
        self.assertEqual(summary['total'], 2)
        self.assertEqual(summary['succeeded'], 1)
        self.assertEqual(summary['failed'], 1)
        self.assertEqual(summary['legacy'], 1)
        self.assertEqual(summary['input_bytes'], 10)
        self.assertEqual(summary['artifact_bytes'], 7)
        self.assertEqual(summary['log_bytes'], 3)
        self.assertEqual(summary['duration_p50_seconds'], 1.5)
        self.assertEqual(len(summary['items']), 2)

    def test_same_task_is_replaced_not_duplicated(self):
        """同一 task ID 重複寫入只保留最新一筆。"""
        result = self.make_result('c' * 32)
        worker_history.record(self.state, result)
        result['status'] = 'failed'
        worker_history.record(self.state, result)
        records = worker_history._read(worker_history.ledger_path(self.state))
        self.assertEqual(len(records), 1)
        self.assertEqual(records['c' * 32]['status'], 'failed')

    def test_summary_percentiles_and_time_windows(self):
        """p50／p95 與 24 小時、7 天視窗由完成時間計算。"""
        now = datetime.now(timezone.utc)
        for index, duration in enumerate((10, 20, 30, 40)):
            task_id = str(index) * 32
            result = self.make_result(task_id, duration=duration)
            result['ended_at'] = (now - timedelta(hours=index * 30)).isoformat()
            (self.state / task_id / 'result.json').write_text(
                json.dumps(result), encoding='utf-8')
            worker_history.record(self.state, result)
        summary = worker_history.summary(self.state, limit=10)
        self.assertEqual(summary['duration_p50_seconds'], 20)
        self.assertEqual(summary['duration_p95_seconds'], 40)
        self.assertEqual(summary['last_24h'], 1)
        self.assertEqual(summary['last_7d'], 4)

    def test_ledger_is_trimmed_to_record_limit(self):
        """超過上限時保留最新紀錄並標記 truncated。"""
        with patch.object(worker_history, 'MAX_RECORDS', 2):
            for index in range(3):
                result = self.make_result(str(index) * 32)
                worker_history.record(self.state, result)
            summary = worker_history.summary(self.state, limit=10)
        self.assertEqual(summary['total'], 2)
        self.assertTrue(summary['truncated'])

    def test_history_operation_returns_summary_and_active_task(self):
        """history 讀取不需要 Docker，且會附上目前 active_task。"""
        result = self.make_result('d' * 32)
        worker_history.record(self.state, result)
        active = {'task_id': 'e' * 32, 'status': 'running',
                  'started_at': datetime.now(timezone.utc).isoformat()}
        (self.state / 'peer-active.json').write_text(json.dumps(active), encoding='utf-8')
        with patch.object(openbuildnet, 'STATE', self.state):
            reply = peer._receive({'operation': 'history', 'limit': 5})
        self.assertEqual(reply['schema'], worker_history.SCHEMA)
        self.assertEqual(reply['total'], 1)
        self.assertEqual(reply['active_task'], active)

    def test_history_limit_is_bounded(self):
        """history limit 超出範圍時拒絕，不讓回應無上限。"""
        with patch.object(openbuildnet, 'STATE', self.state):
            with self.assertRaises(ValueError):
                peer._receive({'operation': 'history', 'limit': 500})
            with self.assertRaises(ValueError):
                peer._receive({'operation': 'history', 'limit': 0})


if __name__ == '__main__':
    unittest.main()
