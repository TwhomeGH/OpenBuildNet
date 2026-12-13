"""驗證 V6 探針的來源檔案與命令列入口存在。"""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class MacroProbeV6Tests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
