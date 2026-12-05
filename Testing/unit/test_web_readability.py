"""驗證 web 原始碼保持可讀換行，且不重新引入 innerHTML。"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / 'web'
MAX_LINE = 200


class WebReadabilityTests(unittest.TestCase):
    def web_files(self):
        """列出目前與未來的瀏覽器端原始碼；模組目錄可能還不存在。"""
        files = [WEB / 'index.html', WEB / 'login.html', WEB / 'style.css', WEB / 'app.js']
        modules = WEB / 'js'
        if modules.is_dir():
            files.extend(sorted(modules.glob('*.js')))
        return [path for path in files if path.is_file()]

    def test_lines_are_bounded(self):
        """避免再次把多個語句壓回單一長行。"""
        for path in self.web_files():
            relative = path.relative_to(ROOT)
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                self.assertLessEqual(
                    len(line), MAX_LINE,
                    f'{relative}:{number} 行長 {len(line)} 超過 {MAX_LINE}',
                )

    def test_no_inner_html(self):
        """維持 textContent 的 XSS 防線，不因重構改用 innerHTML。"""
        for path in self.web_files():
            self.assertNotIn('innerHTML', path.read_text(encoding='utf-8'),
                             f'{path.relative_to(ROOT)} 使用了 innerHTML')

    def test_index_loads_module_entry(self):
        """HTML 必須以 module 載入入口，瀏覽器才會解析相對 import。"""
        text = (WEB / 'index.html').read_text(encoding='utf-8')
        self.assertIn('type="module"', text)
        self.assertIn('src="/app.js"', text)

    def test_relative_imports_resolve(self):
        """入口與模組的相對 import 都必須指向存在的檔案，避免執行期 404。"""
        files = [WEB / 'app.js', *sorted((WEB / 'js').glob('*.js'))]
        for path in files:
            text = path.read_text(encoding='utf-8')
            for target in re.findall(r"""from\s+['"](\./[^'"]+)['"]""", text):
                resolved = (path.parent / target).resolve()
                self.assertTrue(resolved.is_file(), f'{path.relative_to(ROOT)} 匯入不存在的 {target}')

if __name__ == '__main__':
    unittest.main()
