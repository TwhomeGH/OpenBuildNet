"""驗證 release 封裝、部署驗證與回滾流程。"""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import deploy_worker as deployer

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
COMMIT = 'a' * 40


def clean_version(commit=COMMIT):
    """產生可重複使用的乾淨版本資訊。"""
    return {'commit': commit, 'dirty': False, 'built_at': None, 'source': 'git'}


class FakeTransport:
    """記錄上傳與腳本，並依序回傳預設輸出。"""

    def __init__(self, replies=()):
        self.replies = list(replies)
        self.uploads = []
        self.scripts = []

    def upload(self, local, name):
        self.uploads.append((str(local), name))

    def script(self, text):
        self.scripts.append(text)
        return self.replies.pop(0) if self.replies else ''


class ReleaseTests(unittest.TestCase):
    def test_release_name_uses_utc_stamp_and_commit(self):
        """release 名稱同時帶 UTC 時間與 commit 前七碼。"""
        self.assertEqual(deployer.release_name({'commit': COMMIT}, NOW),
                         '20261203T120000Z-aaaaaaa')

    def test_install_script_is_guarded_and_atomic(self):
        """安裝腳本限制 release 路徑、以 mv -T 切換並保留 legacy。"""
        script = deployer.install_script('20261203T120000Z-aaaaaaa', 'bundle.tar.gz')
        for marker in ('case "$release" in', 'rm -rf "$release"', 'mv -T',
                       'ln -sfn', 'releases/current', 'legacy-', 'version.json',
                       '__PREVIOUS__', '__MONITOR__', 'systemctl --user restart'):
            self.assertIn(marker, script)
        self.assertIn('bundle.tar.gz', script)
        self.assertIn('ln -sfn "20261203T120000Z-aaaaaaa"', script)

    def test_package_release_writes_flat_payload(self):
        """封裝結果是扁平程式檔、schemas 與 bundle 來源的 version.json。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'scripts').mkdir()
            (root / 'schemas').mkdir()
            for code in deployer.CODE_FILES:
                (root / 'scripts' / code).write_text('pass\n', encoding='utf-8')
            (root / 'schemas' / 'x.schema.json').write_text('{}', encoding='utf-8')
            with patch.object(deployer.version_info, 'git_version',
                              side_effect=lambda *args, **kwargs: clean_version()):
                release = deployer.package_release(root, NOW)
            self.assertEqual(release['name'], '20261203T120000Z-aaaaaaa')
            for code in deployer.CODE_FILES:
                self.assertTrue((release['payload'] / code).is_file())
            self.assertTrue((release['payload'] / 'schemas' / 'x.schema.json').is_file())
            stored = json.loads((release['payload'] / 'version.json').read_text(encoding='utf-8'))
            self.assertEqual(stored['source'], 'bundle')
            self.assertEqual(stored['commit'], COMMIT)
            self.assertTrue(release['archive'].is_file())


class DeployTests(unittest.TestCase):
    def release(self):
        """測試用的封裝結果。"""
        return {'name': '20261203T120000Z-aaaaaaa', 'archive': Path('release.tar.gz'),
                'version': {'commit': COMMIT, 'dirty': False,
                            'built_at': '2026-12-03T12:00:00+00:00', 'source': 'bundle'}}

    def test_deploy_refuses_dirty_tree(self):
        """未提交的 scripts／schemas 預設不部署。"""
        transport = FakeTransport()
        with patch.object(deployer.version_info, 'read_version',
                          return_value={**clean_version(), 'dirty': True}):
            with self.assertRaises(SystemExit):
                deployer.deploy('build-arch', transport=transport)
        self.assertEqual(transport.uploads, [])

    def test_deploy_verifies_installed_commit(self):
        """部署後以 capabilities 核對 worker 回報的 commit。"""
        transport = FakeTransport([
            '__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n__INSTALLED__ok\n',
            '',
            json.dumps({'worker_version': {'commit': COMMIT}}),
        ])
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=self.release()),
        ):
            result = deployer.deploy('build-arch', transport=transport)
        self.assertEqual(result['name'], self.release()['name'])
        self.assertEqual(transport.uploads[0][1], 'openbuildnet-20261203T120000Z-aaaaaaa.tar.gz')
        self.assertIn('releases/20261203T120000Z-aaaaaaa', transport.scripts[0])

    def test_deploy_rolls_back_on_version_mismatch(self):
        """部署後版本不符時切回上一個 release 並回報。"""
        transport = FakeTransport([
            '__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n',
            '',
            json.dumps({'worker_version': {'commit': 'c' * 40}}),
            '__SWITCHED__20261203T110000Z-bbbbbbb\n',
        ])
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=self.release()),
        ):
            with self.assertRaises(SystemExit):
                deployer.deploy('build-arch', transport=transport)
        self.assertTrue(any('20261203T110000Z-bbbbbbb' in script
                            and 'current.tmp' in script for script in transport.scripts))


class FailingTransport(FakeTransport):
    """第一次執行腳本即失敗，用於驗證中途失敗的回滾。"""

    def __init__(self, output):
        super().__init__()
        self.output = output

    def script(self, text):
        self.scripts.append(text)
        if len(self.scripts) == 1:
            raise deployer.RemoteScriptError('boom', self.output)
        return ''


class DeployFailureTests(unittest.TestCase):
    def test_install_failure_rolls_back_after_previous_marker(self):
        """切換前已印出 previous，安裝失敗時仍會嘗試切回。"""
        transport = FailingTransport('__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n')
        release = {'name': '20261203T120000Z-aaaaaaa', 'archive': Path('release.tar.gz'),
                   'version': {'commit': COMMIT, 'dirty': False,
                               'built_at': 'x', 'source': 'bundle'}}
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=release),
        ):
            with self.assertRaises(SystemExit):
                deployer.deploy('build-arch', transport=transport)
        self.assertTrue(any('20261203T110000Z-bbbbbbb' in script
                            for script in transport.scripts))


class RollbackTests(unittest.TestCase):
    def test_rollback_switches_and_verifies(self):
        """回滾腳本排除 legacy 與 current，切換後仍能取得 capabilities。"""
        transport = FakeTransport([
            '__ROLLED_BACK__20261203T110000Z-bbbbbbb\n',
            json.dumps({'worker_version': {'commit': 'b' * 40}}),
        ])
        output = deployer.rollback('build-arch', transport=transport)
        self.assertEqual(output, '20261203T110000Z-bbbbbbb')
        self.assertIn('legacy-', transport.scripts[0])
        self.assertIn('mv -T', transport.scripts[0])
        self.assertIn('ln -sfn "$target"', transport.scripts[0])
        self.assertNotIn('ln -sfn "releases/$target"', transport.scripts[0])

    def test_rollback_without_previous_release_fails(self):
        """沒有其他 release 時明確失敗，不切換。"""
        transport = FakeTransport(['__NO_PREVIOUS__\n'])
        with self.assertRaises(SystemExit):
            deployer.rollback('build-arch', transport=transport)


if __name__ == '__main__':
    unittest.main()
