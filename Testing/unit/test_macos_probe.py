"""驗證 V6 探針來源與 macos-probe 產物保留政策。"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import macos_probe


class MacosProbeV6Tests(unittest.TestCase):
    def test_v6_sources_are_present(self):
        """包裝 V6 所需的 Swift 來源不可缺漏。"""
        files = [
            'examples/ipad-build-service/V6/ProbeVariant.swift',
            'examples/ipad-build-service/V3/ContentView.swift',
            'examples/ipad-build-service/V3/WorkspaceProbe.swift',
            'examples/ipad-build-service/V3/ToolchainProbe.swift',
            'examples/ipad-build-service/Offline/SubmissionPanel.swift',
        ]
        for relative in files:
            self.assertTrue((ROOT / relative).is_file(), relative)

    def test_v6_is_in_help(self):
        """macos_probe 提供 --v6，不依賴 Mac 才能列出說明。"""
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'scripts/macos_probe.py'), '--help'],
            cwd=ROOT, capture_output=True, text=True, encoding='utf-8',
            errors='replace', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--v6', result.stdout)


class MacosProbeRetentionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = datetime.now(timezone.utc).timestamp()

    def tearDown(self):
        self.temp.cleanup()

    def make_task(self, name, size=0, age_seconds=0, result=None):
        """建立指定大小與年齡的任務目錄。"""
        task = self.root / name
        task.mkdir()
        if size:
            (task / 'artifact.bin').write_bytes(b'x' * size)
        if result is not None:
            (task / 'result.json').write_text(json.dumps(result), encoding='utf-8')
        stamp = self.now - age_seconds
        os.utime(task, (stamp, stamp))
        return task

    def test_removes_oldest_when_over_run_limit(self):
        """超過任務數上限時，先移除最舊目錄。"""
        old = self.make_task('a' * 32, size=10, age_seconds=300)
        middle = self.make_task('b' * 32, size=10, age_seconds=200)
        new = self.make_task('c' * 32, size=10, age_seconds=100)
        removed, kept, total = macos_probe.prune_runs(
            self.root, keep_runs=2, keep_bytes=10 ** 9)
        self.assertEqual([path.name for path, _ in removed], [old.name])
        self.assertFalse(old.exists())
        self.assertTrue(middle.exists())
        self.assertTrue(new.exists())
        self.assertEqual((kept, total), (2, 20))

    def test_protects_current_and_non_task_directories(self):
        """目前任務與非 task ID 目錄不參與清理。"""
        current = self.make_task('a' * 32, size=10, age_seconds=300)
        other = self.make_task('b' * 32, size=10, age_seconds=200)
        notes = self.root / 'notes'
        notes.mkdir()
        (notes / 'keep.txt').write_text('keep', encoding='utf-8')
        removed, kept, total = macos_probe.prune_runs(
            self.root, keep_runs=0, keep_bytes=0, protect=[current])
        self.assertEqual([path.name for path, _ in removed], [other.name])
        self.assertTrue(current.exists())
        self.assertTrue(notes.exists())
        self.assertFalse(other.exists())
        self.assertEqual((kept, total), (1, 10))

    def test_keeps_active_running_task(self):
        """近六小時內仍在執行的任務不應被清理。"""
        active = self.make_task('a' * 32, size=10, result={
            'status': 'running',
            'started_at': datetime.now(timezone.utc).isoformat(),
        })
        removed, kept, total = macos_probe.prune_runs(
            self.root, keep_runs=0, keep_bytes=0)
        self.assertEqual(removed, [])
        self.assertTrue(active.exists())
        self.assertEqual(kept, 1)
        self.assertGreaterEqual(total, 10)

    def test_stale_running_task_can_be_removed(self):
        """超過六小時的 running 殘留視為中斷，可被清理。"""
        stale = self.make_task('a' * 32, size=10, result={
            'status': 'running',
            'started_at': (datetime.now(timezone.utc) - timedelta(hours=7)).isoformat(),
        })
        removed, kept, total = macos_probe.prune_runs(
            self.root, keep_runs=0, keep_bytes=0)
        self.assertEqual([path.name for path, _ in removed], [stale.name])
        self.assertFalse(stale.exists())
        self.assertEqual((kept, total), (0, 0))

    def test_removes_oldest_until_byte_limit(self):
        """超過總大小上限時，移除最舊目錄直到符合。"""
        old = self.make_task('a' * 32, size=8, age_seconds=300)
        new = self.make_task('b' * 32, size=8, age_seconds=100)
        removed, kept, total = macos_probe.prune_runs(
            self.root, keep_runs=99, keep_bytes=10)
        self.assertEqual([path.name for path, _ in removed], [old.name])
        self.assertFalse(old.exists())
        self.assertTrue(new.exists())
        self.assertEqual((kept, total), (1, 8))


class MacosProbeRemoteTests(unittest.TestCase):
    def test_remote_command_contains_limit_and_protection(self):
        """遠端清理命令只處理 task ID，並保護目前任務。"""
        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout='', stderr='')
        with mock.patch.object(macos_probe.subprocess, 'run', return_value=completed) as run:
            macos_probe.prune_remote(['ssh', 'mac'], 5, ['a' * 32])
        script = run.call_args.args[0][-1]
        self.assertIn('keep=5', script)
        self.assertIn('a' * 32, script)
        self.assertIn('grep -Eq', script)
        self.assertIn('rm -rf', script)


if __name__ == '__main__':
    unittest.main()
