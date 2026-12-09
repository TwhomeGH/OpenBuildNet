"""驗證批次命令共用的節點設定解析與參數衝突。"""
from pathlib import Path
import tempfile
import unittest

import nodes_config


class NodesConfigTests(unittest.TestCase):
    def test_command_peers_reads_config_and_validates_aliases(self):
        """--all 讀設定；單一 peer 直接驗證；錯誤參數明確拒絕。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard.toml'
            path.write_text('peers = ["a", "build-arch"]\n', encoding='utf-8')
            self.assertEqual(nodes_config.command_peers(None, True, path),
                             ['a', 'build-arch'])
            self.assertEqual(nodes_config.command_peers('build-arch', False, path),
                             ['build-arch'])
            with self.assertRaises(ValueError):
                nodes_config.command_peers(None, False, path)
            with self.assertRaises(ValueError):
                nodes_config.command_peers('a', True, path)
            with self.assertRaises(ValueError):
                nodes_config.command_peers('bad alias', False, path)
            missing = Path(temporary) / 'missing.toml'
            with self.assertRaises(ValueError):
                nodes_config.command_peers(None, True, missing)

    def test_command_peers_rejects_invalid_config_shape(self):
        """peers 不是字串陣列時不進批次流程。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard.toml'
            path.write_text('peers = "a"\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                nodes_config.command_peers(None, True, path)

    def test_host_resolution_reads_config_and_cli_override(self):
        """host 省略時讀設定；CLI 明確指定時覆寫；缺少時回 loopback。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard.toml'
            path.write_text('host = "0.0.0.0"\npeers = ["a"]\n', encoding='utf-8')
            self.assertEqual(nodes_config.load_host(path), '0.0.0.0')
            self.assertEqual(nodes_config.resolve_host(None, path)[0], '0.0.0.0')
            self.assertEqual(nodes_config.resolve_host('127.0.0.1', path)[0], '127.0.0.1')
            path.write_text('peers = ["a"]\n', encoding='utf-8')
            self.assertIsNone(nodes_config.load_host(path))
            self.assertEqual(nodes_config.resolve_host(None, path)[0], '127.0.0.1')
            bad = Path(temporary) / 'bad.toml'
            bad.write_text('host = 1\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                nodes_config.load_host(bad)

    def test_maintenance_supports_indefinite_and_expiry(self):
        """維護表支援 true 與帶時區時間；false 與空表不納入。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'dashboard.toml'
            path.write_text(
                '[maintenance]\na = true\nb = "2026-12-09T18:00:00+08:00"\nc = false\n',
                encoding='utf-8',
            )
            table = nodes_config.load_maintenance(path)
            self.assertIsNone(table['a'])
            self.assertEqual(table['b'].isoformat(), '2026-12-09T18:00:00+08:00')
            self.assertNotIn('c', table)
            path.write_text('[maintenance]\n', encoding='utf-8')
            self.assertEqual(nodes_config.load_maintenance(path), {})
            path.write_text('maintenance = ["a"]\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                nodes_config.load_maintenance(path)
            path.write_text('[maintenance]\na = "2026-12-09T18:00:00"\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                nodes_config.load_maintenance(path)


if __name__ == '__main__':
    unittest.main()
