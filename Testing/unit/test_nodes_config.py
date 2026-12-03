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


if __name__ == '__main__':
    unittest.main()
