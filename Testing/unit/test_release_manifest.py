"""驗證 release manifest 的內容識別、相容性、簽章與過期／撤回規則。"""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import release_manifest

COMMIT = 'a' * 40
NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
OPENSSL = shutil.which('openssl')


def make_tree(root):
    """建立最小 scripts／schemas 樹並回傳打包檔案清單。"""
    scripts = root / 'scripts'
    schemas = root / 'schemas'
    scripts.mkdir()
    schemas.mkdir()
    (scripts / 'openbuildnet_peer.py').write_text('print(1)\n', encoding='utf-8')
    (schemas / 'x.schema.json').write_text('{}\n', encoding='utf-8')
    return [scripts / 'openbuildnet_peer.py', schemas / 'x.schema.json']


def make_manifest(root):
    """建立可驗證的 manifest 與壓縮檔。"""
    digest = release_manifest.source_digest(root, make_tree(root))
    release_id = release_manifest.make_release_id(COMMIT, digest)
    archive = root / 'release.tar.gz'
    archive.write_bytes(b'archive-bytes')
    version = {
        'commit': COMMIT, 'dirty': False,
        'built_at': '2026-12-03T12:00:00+00:00', 'source': 'bundle',
        'release_id': release_id, 'content_sha256': digest,
        'protocol_version': 1, 'features': ['diagnostics'],
    }
    manifest = release_manifest.build_manifest(
        release_id, version, digest, archive, created_at=NOW)
    return manifest, archive, digest


class ManifestTests(unittest.TestCase):
    def test_source_digest_tracks_content_and_paths(self):
        """相同內容與路徑得到同一雜湊；內容或路徑變更都要改變。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = make_tree(root)
            first = release_manifest.source_digest(root, files)
            self.assertEqual(first, release_manifest.source_digest(root, files))
            (root / 'scripts' / 'openbuildnet_peer.py').write_text('print(2)\n',
                                                                   encoding='utf-8')
            second = release_manifest.source_digest(root, files)
            self.assertNotEqual(first, second)
            moved = root / 'scripts' / 'renamed.py'
            (root / 'scripts' / 'openbuildnet_peer.py').replace(moved)
            third = release_manifest.source_digest(root, [moved, files[1]])
            self.assertNotEqual(second, third)

    def test_release_id_is_commit_and_digest_prefix(self):
        """release_id 由 commit 與內容雜湊前 12 碼組成。"""
        digest = 'b' * 64
        self.assertEqual(release_manifest.make_release_id(COMMIT, digest),
                         'a' * 12 + '-' + 'b' * 12)
        with self.assertRaises(ValueError):
            release_manifest.make_release_id('short', digest)
        with self.assertRaises(ValueError):
            release_manifest.make_release_id(COMMIT, 'not-a-digest')

    def test_build_and_validate_manifest(self):
        """manifest 記錄 archive 雜湊、worker 協定與相容性。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, archive, digest = make_manifest(root)
            release_manifest.validate_manifest(manifest, now=NOW)
            self.assertEqual(manifest['archive']['size'], archive.stat().st_size)
            self.assertEqual(manifest['archive']['sha256'],
                             release_manifest._archive_info(archive)['sha256'])
            self.assertEqual(manifest['worker']['content_sha256'], digest)
            self.assertEqual(manifest['worker']['protocol_version'], 1)
            self.assertEqual(manifest['compatibility'],
                             {'min_bootstrap': release_manifest.MIN_BOOTSTRAP,
                              'min_dashboard': release_manifest.MIN_DASHBOARD})
            release_manifest.verify_archive(manifest, archive)
            archive.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                release_manifest.verify_archive(manifest, archive)

    def test_rejects_yanked_and_expired(self):
        """撤回或過期的 manifest 不得安裝。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, _, _ = make_manifest(root)
            yanked = json.loads(json.dumps(manifest))
            yanked['yanked'] = True
            with self.assertRaises(ValueError):
                release_manifest.validate_manifest(yanked, now=NOW)
            expired = json.loads(json.dumps(manifest))
            expired['expires_at'] = '2026-12-02T00:00:00+00:00'
            with self.assertRaises(ValueError):
                release_manifest.validate_manifest(expired, now=NOW)

    def test_rejects_identity_mismatch(self):
        """release_id 與 worker／commit／digest 不一致時拒絕。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, _, _ = make_manifest(root)
            bad = json.loads(json.dumps(manifest))
            bad['worker']['release_id'] = 'a' * 12 + '-' + 'd' * 12
            with self.assertRaises(ValueError):
                release_manifest.validate_manifest(bad, now=NOW)

    def test_read_write_manifest_round_trip(self):
        """manifest 以 JSON 原子寫入並可讀回。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, _, _ = make_manifest(root)
            path = root / 'manifest.json'
            release_manifest.write_manifest(path, manifest)
            self.assertEqual(release_manifest.read_manifest(path), manifest)
            self.assertTrue(release_manifest.is_same_release(
                {'release_id': manifest['release_id']}, manifest))
            self.assertFalse(release_manifest.is_same_release(
                {'release_id': 'other'}, manifest))
            content = manifest['worker']['content_sha256']
            self.assertTrue(release_manifest.is_same_release(
                {'release_id': 'other', 'content_sha256': content}, manifest))
            self.assertFalse(release_manifest.is_same_release(
                {'release_id': manifest['release_id'], 'content_sha256': 'c' * 64}, manifest))

    @unittest.skipUnless(OPENSSL, '需要 OpenSSL 產生 Ed25519 金鑰')
    def test_sign_and_verify_manifest(self):
        """簽章涵蓋 canonical manifest；內容被竄改時驗證失敗。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, _, _ = make_manifest(root)
            private = root / 'release-key.pem'
            public = root / 'release-key.pub'
            release_manifest.generate_keypair(private, public)
            release_manifest.sign_manifest(manifest, private, key_id='test-key')
            release_manifest.validate_manifest(manifest, require_signature=True)
            release_manifest.verify_manifest(manifest, public)
            self.assertEqual(manifest['signature']['algorithm'], 'ed25519')
            self.assertEqual(manifest['signature']['key_id'], 'test-key')
            tampered = json.loads(json.dumps(manifest))
            tampered['notes'] = 'changed after signing'
            with self.assertRaises(ValueError):
                release_manifest.verify_manifest(tampered, public)

    def test_validate_requires_signature_when_requested(self):
        """require_signature 會拒絕未簽章 manifest。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest, _, _ = make_manifest(root)
            with self.assertRaises(ValueError):
                release_manifest.validate_manifest(manifest, require_signature=True)


if __name__ == '__main__':
    unittest.main()
