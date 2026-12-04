"""驗證 release 封裝、部署驗證與回滾流程。"""
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import deploy_worker as deployer

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
COMMIT = 'a' * 40
CONTENT = 'b' * 64
RELEASE_ID = 'a' * 12 + '-' + 'b' * 12
ARCHIVE_SHA = 'c' * 64


def clean_version(commit=COMMIT):
    """產生可重複使用的乾淨版本資訊。"""
    return {'commit': commit, 'dirty': False, 'built_at': None, 'source': 'git',
            'release_id': None, 'content_sha256': None,
            'protocol_version': 1,
            'features': ['capabilities', 'diagnostics', 'submit', 'cleanup_pending']}


def manifest():
    """產生與 clean_version 一致的測試 manifest。"""
    return {
        'manifest_schema_version': 1,
        'release_id': RELEASE_ID,
        'channel': 'stable',
        'created_at': '2026-12-03T12:00:00+00:00',
        'archive': {'name': 'release.tar.gz', 'sha256': ARCHIVE_SHA, 'size': 1},
        'worker': {
            'commit': COMMIT, 'dirty': False,
            'built_at': '2026-12-03T12:00:00+00:00', 'source': 'bundle',
            'release_id': RELEASE_ID, 'content_sha256': CONTENT,
            'protocol_version': 1, 'features': ['capabilities', 'diagnostics'],
        },
        'compatibility': {'min_bootstrap': 1, 'min_dashboard': 1},
        'yanked': False, 'expires_at': None, 'signature': None,
    }


def worker_version(release=RELEASE_ID, commit=COMMIT, protocol=1, content=None):
    """產生 capabilities 回覆中的 worker_version。"""
    data = {'commit': commit, 'release_id': release, 'protocol_version': protocol}
    if content:
        data['content_sha256'] = content
    return {'worker_version': data}


def sample_release():
    """產生測試用的封裝結果；簽章驗證由測試 patch。"""
    data = manifest()
    data['signature'] = {
        'algorithm': 'ed25519', 'key_id': 'test-key',
        'value': base64.b64encode(b'x' * 64).decode('ascii'),
    }
    return {'name': '20261203T120000Z-aaaaaaa', 'archive': Path('release.tar.gz'),
            'manifest_path': Path('manifest.json'),
            'canonical_path': Path('manifest.canonical.json'),
            'signature_path': Path('manifest.signature.bin'),
            'public_key_path': Path('release-public-key.pem'),
            'manifest': data, 'version': {**data['worker']}}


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

    def test_local_time_includes_offset(self):
        """manifest 的 UTC 時間以本地時間顯示並標出偏移。"""
        text = deployer.local_time('2026-12-03T23:34:53+00:00')
        self.assertRegex(
            text, r'^\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}（本地 UTC[+-]\d{2}:\d{2}）$')
        self.assertEqual(deployer.local_time(None), '未知')

    def test_install_script_is_guarded_and_atomic(self):
        """安裝腳本限制 release 路徑、以 mv -T 切換並保留 legacy。"""
        script = deployer.install_script('20261203T120000Z-aaaaaaa', 'bundle.tar.gz')
        for marker in ('case "$release" in', 'rm -rf "$release"', 'mv -T',
                       'ln -sfn', 'releases/current', 'legacy-', 'version.json',
                       '__PREVIOUS__', '__MONITOR__', 'systemctl --user restart'):
            self.assertIn(marker, script)
        self.assertIn('bundle.tar.gz', script)
        self.assertIn('ln -sfn "20261203T120000Z-aaaaaaa"', script)
        checked = deployer.install_script(
            '20261203T120000Z-aaaaaaa', 'bundle.tar.gz',
            remote_manifest='bundle.manifest.json', release_id=RELEASE_ID,
            archive_sha256=ARCHIVE_SHA)
        for marker in ('sha256sum', ARCHIVE_SHA, RELEASE_ID, 'bundle.manifest.json',
                       'manifest.json', 'd.get("release_id")'):
            self.assertIn(marker, checked)
        signed = deployer.install_script(
            '20261203T120000Z-aaaaaaa', 'bundle.tar.gz',
            remote_manifest='bundle.manifest.json',
            remote_canonical='bundle.payload', remote_signature='bundle.signature',
            remote_public_key='bundle.public.pem', release_id=RELEASE_ID,
            archive_sha256=ARCHIVE_SHA)
        for marker in ('pkeyutl -verify', 'trust/release-public-key.pem',
                       'bundle.payload', 'bundle.signature', 'bundle.public.pem'):
            self.assertIn(marker, signed)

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
                release = deployer.package_release(root, NOW, signing_key=None)
            self.assertEqual(release['name'], '20261203T120000Z-aaaaaaa')
            for code in deployer.CODE_FILES:
                self.assertTrue((release['payload'] / code).is_file())
            self.assertTrue((release['payload'] / 'schemas' / 'x.schema.json').is_file())
            stored = json.loads((release['payload'] / 'version.json').read_text(encoding='utf-8'))
            self.assertEqual(stored['source'], 'bundle')
            self.assertEqual(stored['commit'], COMMIT)
            self.assertTrue(release['archive'].is_file())
            self.assertTrue(release['manifest_path'].is_file())
            self.assertEqual(release['manifest']['release_id'], stored['release_id'])
            self.assertEqual(release['manifest']['archive']['sha256'],
                             deployer.release_manifest._archive_info(release['archive'])['sha256'])
            self.assertEqual(release['manifest']['worker']['protocol_version'],
                             stored['protocol_version'])
            self.assertIn('diagnostics', release['manifest']['worker']['features'])
            deployer.release_manifest.validate_manifest(release['manifest'])
            self.assertIsNone(release['canonical_path'])
            self.assertIsNone(release['signature_path'])
            self.assertIsNone(release['manifest']['signature'])

    @unittest.skipUnless(shutil.which('openssl'), '需要 OpenSSL')
    def test_package_release_signs_manifest(self):
        """正式封裝會簽章並立即以公鑰驗證。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'scripts').mkdir()
            (root / 'schemas').mkdir()
            for code in deployer.CODE_FILES:
                (root / 'scripts' / code).write_text('pass\n', encoding='utf-8')
            (root / 'schemas' / 'x.schema.json').write_text('{}', encoding='utf-8')
            private = root / 'release.pem'
            public = root / 'release.pub'
            deployer.release_manifest.generate_keypair(private, public)
            with patch.object(deployer.version_info, 'git_version',
                              side_effect=lambda *args, **kwargs: clean_version()):
                release = deployer.package_release(
                    root, NOW, signing_key=private, public_key=public, key_id='test-key')
            self.assertEqual(release['manifest']['signature']['key_id'], 'test-key')
            self.assertTrue(release['canonical_path'].is_file())
            self.assertTrue(release['signature_path'].is_file())
            deployer.release_manifest.verify_manifest(release['manifest'], public)
            deployer.release_manifest.validate_manifest(
                release['manifest'], require_signature=True)


class DeployTests(unittest.TestCase):
    def setUp(self):
        """部署流程的簽章驗證另由 release_manifest 測試；這裡只驗流程。"""
        patcher = patch.object(deployer.release_manifest, 'verify_manifest', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def release(self):
        """測試用的封裝結果。"""
        return sample_release()

    def test_deploy_refuses_dirty_tree(self):
        """未提交的 scripts／schemas 預設不部署。"""
        transport = FakeTransport()
        with patch.object(deployer.version_info, 'read_version',
                          return_value={**clean_version(), 'dirty': True}):
            with self.assertRaises(SystemExit):
                deployer.deploy('build-arch', transport=transport)
        self.assertEqual(transport.uploads, [])

    def test_deploy_refuses_unsigned_manifest(self):
        """沒有簽章的 release 不得進入上傳或安裝流程。"""
        release = sample_release()
        release['manifest']['signature'] = None
        transport = FakeTransport()
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=release),
        ):
            with self.assertRaises(SystemExit):
                deployer.deploy('build-arch', transport=transport)
        self.assertEqual(transport.uploads, [])

    def test_deploy_verifies_installed_release_and_protocol(self):
        """部署後以 capabilities 核對 release_id 與協定，不只比 commit。"""
        transport = FakeTransport([
            json.dumps(worker_version(release='old')),
            '__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n__INSTALLED__ok\n',
            '',
            json.dumps(worker_version()),
        ])
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=self.release()),
        ):
            result = deployer.deploy('build-arch', transport=transport)
        self.assertEqual(result['name'], self.release()['name'])
        self.assertEqual(transport.uploads[0][1], 'openbuildnet-20261203T120000Z-aaaaaaa.tar.gz')
        self.assertEqual(transport.uploads[3][1],
                         'openbuildnet-20261203T120000Z-aaaaaaa.manifest.json')
        self.assertIn('releases/20261203T120000Z-aaaaaaa', transport.scripts[1])
        self.assertIn(ARCHIVE_SHA, transport.scripts[1])
        self.assertIn('pkeyutl -verify', transport.scripts[1])
        self.assertIn('trust/release-public-key.pem', transport.scripts[1])

    def test_deploy_skips_when_release_id_matches(self):
        """worker 已是同一 release 時不重新上傳；--force 才會重裝。"""
        transport = FakeTransport([json.dumps(worker_version())])
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=self.release()),
        ):
            result = deployer.deploy('build-arch', transport=transport)
        self.assertTrue(result['skipped'])
        self.assertEqual(transport.uploads, [])
        self.assertEqual(len(transport.scripts), 1)

    def test_deploy_skips_when_content_matches_even_if_release_differs(self):
        """文件或本機工具提交改變 release_id，但內容相同時仍略過 worker。"""
        transport = FakeTransport([
            json.dumps(worker_version(release='old', commit='b' * 40, content=CONTENT)),
        ])
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=self.release()),
        ):
            result = deployer.deploy('build-arch', transport=transport)
        self.assertTrue(result['skipped'])
        self.assertEqual(transport.uploads, [])

    def test_deploy_force_reinstalls_same_release(self):
        """force 時即使 release_id 相同仍上傳並驗證。"""
        transport = FakeTransport([
            '__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n',
            '',
            json.dumps(worker_version()),
        ])
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=self.release()),
        ):
            result = deployer.deploy('build-arch', transport=transport, force=True)
        self.assertFalse(result.get('skipped', False))
        self.assertEqual(len(transport.uploads), 5)

    def test_deploy_rolls_back_on_version_mismatch(self):
        """部署後 release 不符時切回上一個 release 並回報。"""
        transport = FakeTransport([
            json.dumps(worker_version(release='old')),
            '__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n',
            '',
            json.dumps(worker_version(release='wrong')),
            '',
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
    """第一次回 capabilities、第二次安裝失敗，用於驗證中途失敗的回滾。"""

    def __init__(self, output):
        super().__init__()
        self.output = output

    def script(self, text):
        self.scripts.append(text)
        if len(self.scripts) == 1:
            return json.dumps(worker_version(release='old'))
        if len(self.scripts) == 2:
            raise deployer.RemoteScriptError('boom', self.output)
        return ''


class DeployFailureTests(unittest.TestCase):
    def setUp(self):
        """部署失敗流程同樣不重複驗證簽章密碼學。"""
        patcher = patch.object(deployer.release_manifest, 'verify_manifest', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_install_failure_rolls_back_after_previous_marker(self):
        """切換前已印出 previous，安裝失敗時仍會嘗試切回。"""
        transport = FailingTransport('__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n')
        release = sample_release()
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=release),
        ):
            with self.assertRaises(SystemExit):
                deployer.deploy('build-arch', transport=transport)
        self.assertTrue(any('20261203T110000Z-bbbbbbb' in script
                            for script in transport.scripts))


class BatchDeployTests(unittest.TestCase):
    def setUp(self):
        """批次部署測試不重複驗證簽章密碼學。"""
        patcher = patch.object(deployer.release_manifest, 'verify_manifest', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_deploy_all_packages_once_and_deploys_each_node(self):
        """批次只封裝一次，逐節點部署並各自驗證。"""
        transports = {
            'a': FakeTransport([
                json.dumps(worker_version('old')),
                '__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n',
                '',
                json.dumps(worker_version()),
            ]),
            'b': FakeTransport([
                json.dumps(worker_version('old')),
                '__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n',
                '',
                json.dumps(worker_version()),
            ]),
        }
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=sample_release()) as package,
        ):
            release, results = deployer.deploy_all(
                ['a', 'b'], transport_factory=lambda peer: transports[peer])
        self.assertEqual(package.call_count, 1)
        self.assertEqual([item['status'] for item in results], ['deployed', 'deployed'])
        self.assertEqual(len(transports['a'].uploads), 5)
        self.assertEqual(len(transports['b'].uploads), 5)
        self.assertEqual(release['manifest']['release_id'], RELEASE_ID)

    def test_deploy_all_continues_after_node_failure(self):
        """單一節點安裝失敗不阻止其他節點，結果明確標示。"""
        transports = {
            'a': FakeTransport([
                json.dumps(worker_version('old')),
                '__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n',
                '',
                json.dumps(worker_version()),
            ]),
            'b': FailingTransport('__PREVIOUS__releases/20261203T110000Z-bbbbbbb\n'),
        }
        with (
            patch.object(deployer.version_info, 'read_version', return_value=clean_version()),
            patch.object(deployer, 'package_release', return_value=sample_release()),
        ):
            _, results = deployer.deploy_all(
                ['a', 'b'], transport_factory=lambda peer: transports[peer])
        self.assertEqual(results[0]['status'], 'deployed')
        self.assertEqual(results[1]['status'], 'failed')
        self.assertIn('安裝腳本失敗', results[1]['message'])

    def test_deploy_all_aborts_before_packaging_when_dirty(self):
        """dirty 工作樹在批次封裝前就拒絕。"""
        with (
            patch.object(deployer.version_info, 'read_version',
                         return_value={**clean_version(), 'dirty': True}),
            patch.object(deployer, 'package_release') as package,
        ):
            with self.assertRaises(SystemExit):
                deployer.deploy_all(['a'])
        package.assert_not_called()

    def test_rollback_all_continues_after_failure(self):
        """批次回滾逐節點執行，失敗不掩蓋其他結果。"""
        with patch.object(deployer, 'rollback', side_effect=['old-a', SystemExit('boom')]):
            results = deployer.rollback_all(
                ['a', 'b'], transport_factory=lambda peer: object())
        self.assertEqual(results[0]['status'], 'rolled_back')
        self.assertEqual(results[0]['target'], 'old-a')
        self.assertEqual(results[1]['status'], 'failed')
        self.assertIn('boom', results[1]['message'])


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
