"""驗證 TypeDoc 前端參考與 web/js 註解一致。"""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
NODE = shutil.which('node') or ''
TYPEDOC = (ROOT / 'node_modules' / 'typedoc').is_dir()


@unittest.skipUnless(NODE and TYPEDOC, '需要 node 與 npm install 安裝的 typedoc')
class WebReferenceTests(unittest.TestCase):
    def test_generated_web_reference_is_current(self):
        """修改 web/js 的 JSDoc 後必須重新生成 Docs/reference/web。"""
        result = subprocess.run(
            [NODE, str(ROOT / 'scripts' / 'render_web_reference.mjs'), '--check'],
            cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=180)
        detail = (result.stdout + result.stderr)[-4000:]
        self.assertEqual(result.returncode, 0, detail)


if __name__ == '__main__':
    unittest.main()
