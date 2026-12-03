"""從 scripts 模組的 docstring 產生 API 參考，避免手寫文件與程式漂移。

預設輸出到 Docs/reference/api；--check 只重新渲染到暫存目錄並比對已提交內容，
供測試在程式註釋變更後提醒重新生成。
"""
import argparse
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MODULES = sorted((ROOT / 'scripts').glob('*.py'))
TARGET = ROOT / 'Docs' / 'reference' / 'api'
FOOTER = 'OpenBuildNet API · 由 scripts 的 docstring 與型別註解生成'


def render(destination):
    """以 pdoc 將 scripts 全部模組輸出到指定目錄。

    Args:
        destination: 空目錄或不存在的新目錄，pdoc 會建立所需檔案。

    Raises:
        SystemExit: 找不到 pdoc 時提示安裝指令。
        subprocess.CalledProcessError: pdoc 無法匯入模組或渲染失敗。"""
    if importlib.util.find_spec('pdoc') is None:
        sys.exit('找不到 pdoc；請執行 uv pip install -r requirements-docs.txt')
    subprocess.run(
        [sys.executable, '-m', 'pdoc', *map(str, MODULES), '-o', str(destination),
         '--no-search', '--no-show-source', '--footer-text', FOOTER],
        check=True,
    )


def normalize(directory):
    """把絕對 repo 路徑與平台專屬 Path repr 換成穩定文字，避免跨機器漂移。

    Args:
        directory: pdoc 輸出目錄；只改寫其中的 HTML 檔。"""
    root = str(ROOT)
    variants = {root, root.replace('\\', '/')}
    for path in directory.rglob('*.html'):
        text = path.read_text(encoding='utf-8')
        for value in variants:
            text = text.replace(value, '<repo>')
        text = text.replace('WindowsPath(', 'Path(').replace('PosixPath(', 'Path(')
        path.write_text(text, encoding='utf-8')


def differences(committed, rendered):
    """比較已提交與重新渲染的輸出，回傳缺少、多餘或內容不同的檔案。

    Args:
        committed: 已提交的參考目錄。
        rendered: 本次重新渲染的暫存目錄。

    Returns:
        人類可讀的差異描述；空清單代表完全一致。"""
    existing = {path.relative_to(committed) for path in committed.rglob('*') if path.is_file()}
    current = {path.relative_to(rendered) for path in rendered.rglob('*') if path.is_file()}
    problems = [f'缺少 {path}' for path in sorted(existing - current)]
    problems += [f'多餘 {path}' for path in sorted(current - existing)]
    for path in sorted(existing & current):
        if (committed / path).read_bytes() != (rendered / path).read_bytes():
            problems.append(f'內容不同 {path}')
    return problems


def sync(rendered):
    """以本次渲染結果覆蓋生成目錄，並移除已不存在的舊頁面。

    Args:
        rendered: 本次重新渲染的暫存目錄；只會更動 TARGET 底下的檔案。"""
    TARGET.mkdir(parents=True, exist_ok=True)
    shutil.copytree(rendered, TARGET, dirs_exist_ok=True)
    for path in sorted(TARGET.rglob('*'), reverse=True):
        if path.is_file() and not (rendered / path.relative_to(TARGET)).is_file():
            path.unlink()
        elif path.is_dir() and not (rendered / path.relative_to(TARGET)).is_dir():
            path.rmdir()


def main():
    """生成或驗證 Docs/reference/api；--check 有差異時回傳 1。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='只比對，不寫入')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        rendered = Path(temporary) / 'api'
        render(rendered)
        normalize(rendered)
        if args.check:
            problems = differences(TARGET, rendered)
            if problems:
                print('API 參考與程式註釋不一致：', *problems, sep='\n  ')
                print('請執行 python scripts/render_reference_docs.py 後提交變更。')
                return 1
            print(f'API 參考與程式註釋一致：{TARGET.relative_to(ROOT)}')
            return 0
        sync(rendered)
        print(f'已更新 {TARGET.relative_to(ROOT)}')
        return 0


if __name__ == '__main__':
    sys.exit(main())
