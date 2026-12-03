"""確保已提交的 API 參考與 scripts 的程式註釋一致。"""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]


class ReferenceDocsTests(unittest.TestCase):
    def test_generated_reference_is_current(self):
        """程式註釋變更後必須重新生成 Docs/reference/api。"""
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'scripts' / 'render_reference_docs.py'), '--check'],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
