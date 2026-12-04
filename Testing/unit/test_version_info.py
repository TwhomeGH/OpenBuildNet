"""驗證版本讀取、打包戳記與本機／worker 比對。"""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from openbuildnet_peer import version_status
import version_info

COMMIT = 'a' * 40


class VersionInfoTests(unittest.TestCase):
    def test_bundle_version_takes_precedence(self):
        """部署目錄有 version.json 時直接採用，不再查 git。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'version.json').write_text(json.dumps({
                'commit': COMMIT, 'dirty': False,
                'built_at': '2026-12-03T00:00:00+00:00', 'source': 'bundle',
            }), encoding='utf-8')
            with patch.object(version_info, '_git', side_effect=AssertionError('不應查詢 git')):
                version = version_info.read_version(root)
        self.assertEqual(version, {'commit': COMMIT, 'dirty': False,
                                   'built_at': '2026-12-03T00:00:00+00:00', 'source': 'bundle',
                                   'release_id': None, 'content_sha256': None,
                                   'protocol_version': None, 'features': []})

    def test_git_fallback_marks_dirty_scripts(self):
        """沒有 version.json 時由 git 推導，並只看 scripts／schemas 的變更。"""
        def fake_git(root, *arguments, **_):
            if arguments[:2] == ('rev-parse', '--show-toplevel'):
                return 'C:/repo'
            if arguments == ('rev-parse', 'HEAD'):
                return COMMIT
            if arguments[:2] == ('status', '--porcelain'):
                return ' M scripts/version_info.py'
            return None

        with patch.object(version_info, '_git', side_effect=fake_git):
            version = version_info.read_version(Path('.'))
        self.assertEqual(version['commit'], COMMIT)
        self.assertTrue(version['dirty'])
        self.assertEqual(version['source'], 'git')
        self.assertIsNone(version['built_at'])
        self.assertIsNone(version['release_id'])
        self.assertEqual(version['protocol_version'], version_info.PROTOCOL_VERSION)
        self.assertEqual(version['features'], list(version_info.FEATURES))

    def test_unknown_without_bundle_or_git(self):
        """兩者都無法判定時回報 unknown，不臆測版本。"""
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(version_info, '_git', return_value=None):
                version = version_info.read_version(Path(temporary))
        self.assertEqual(version, {'commit': None, 'dirty': None,
                                   'built_at': None, 'source': 'unknown',
                                   'release_id': None, 'content_sha256': None,
                                   'protocol_version': None, 'features': []})

    def test_write_version_refuses_without_git(self):
        """打包時取不到 commit 就拒絕產生無法識別的版本檔。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(version_info, 'git_version', return_value=None):
                with self.assertRaises(SystemExit):
                    version_info.write_version(root, root)
            self.assertFalse((root / 'version.json').exists())

    def test_write_version_stamps_bundle(self):
        """打包寫入 commit、建置時間、release 識別與協定欄位。"""
        release = 'a' * 12 + '-' + 'b' * 12
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'git',
                   'release_id': None, 'content_sha256': None,
                   'protocol_version': version_info.PROTOCOL_VERSION,
                   'features': list(version_info.FEATURES)}
            with patch.object(version_info, 'git_version', return_value=dict(git)):
                version = version_info.write_version(root, root, release_id=release,
                                                     content_sha256='b' * 64)
            stored = json.loads((root / 'version.json').read_text(encoding='utf-8'))
        self.assertEqual(version['source'], 'bundle')
        self.assertIsNotNone(version['built_at'])
        self.assertEqual(stored['commit'], COMMIT)
        self.assertEqual(stored['release_id'], release)
        self.assertEqual(stored['content_sha256'], 'b' * 64)
        self.assertEqual(stored['protocol_version'], version_info.PROTOCOL_VERSION)
        self.assertEqual(stored['features'], list(version_info.FEATURES))


class VersionStatusTests(unittest.TestCase):
    def test_consistent_clean_versions(self):
        local = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'git',
                 'protocol_version': 1}
        remote = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'bundle',
                  'protocol_version': 1}
        self.assertEqual(version_status(local, remote), (True, f'版本一致：{COMMIT[:7]}。'))

    def test_missing_worker_version(self):
        local = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'git'}
        consistent, message = version_status(local, None)
        self.assertFalse(consistent)
        self.assertIn('未回報版本', message)

    def test_different_commits(self):
        local = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'git',
                 'protocol_version': 1}
        remote = {'commit': 'b' * 40, 'dirty': False, 'built_at': None, 'source': 'bundle',
                  'protocol_version': 1}
        consistent, message = version_status(local, remote)
        self.assertFalse(consistent)
        self.assertIn('版本不同', message)

    def test_local_dirty_blocks_consistency(self):
        local = {'commit': COMMIT, 'dirty': True, 'built_at': None, 'source': 'git',
                 'protocol_version': 1}
        remote = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'bundle',
                  'protocol_version': 1}
        consistent, message = version_status(local, remote)
        self.assertFalse(consistent)
        self.assertIn('未提交', message)

    def test_release_id_difference_blocks_consistency(self):
        """commit 相同但內容雜湊不同時，release_id 直接揭露差異。"""
        local = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'bundle',
                 'release_id': 'a' * 12 + '-' + 'b' * 12, 'protocol_version': 1}
        remote = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'bundle',
                  'release_id': 'a' * 12 + '-' + 'c' * 12, 'protocol_version': 1}
        consistent, message = version_status(local, remote)
        self.assertFalse(consistent)
        self.assertIn('版本不同', message)

    def test_protocol_difference_blocks_consistency(self):
        """版本相同但協定不同時明確回報，不當成一致。"""
        local = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'git',
                 'protocol_version': 1}
        remote = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'bundle',
                  'protocol_version': 2}
        consistent, message = version_status(local, remote)
        self.assertFalse(consistent)
        self.assertIn('協定不同', message)

    def test_worker_dirty_blocks_consistency(self):
        local = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'git',
                 'protocol_version': 1}
        remote = {'commit': COMMIT, 'dirty': True, 'built_at': None, 'source': 'bundle',
                  'protocol_version': 1}
        consistent, message = version_status(local, remote)
        self.assertFalse(consistent)
        self.assertIn('worker', message)

    def test_missing_worker_protocol_blocks_consistency(self):
        """舊 worker 未回報協定時不能當成一致，需標示更新。"""
        local = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'git',
                 'protocol_version': 1}
        remote = {'commit': COMMIT, 'dirty': False, 'built_at': None, 'source': 'bundle'}
        consistent, message = version_status(local, remote)
        self.assertFalse(consistent)
        self.assertIn('未回報協定', message)


if __name__ == '__main__':
    unittest.main()
