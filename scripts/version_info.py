"""讀取執行中程式的版本；部署目錄優先使用 version.json，開發目錄回退到 git。"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from typing import TypedDict


class WorkerVersion(TypedDict):
    """worker 回報的程式版本；缺少 version.json 且無 git 時為 unknown。"""

    commit: str | None
    """完整 git commit；無法判定時為 None。"""

    dirty: bool | None
    """scripts 或 schemas 是否含未提交變更；無法判定時為 None。"""

    built_at: str | None
    """打包時間（UTC ISO 8601）；直接讀 git 的開發目錄為 None。"""

    source: str
    """bundle（部署的 version.json）、git（開發目錄）或 unknown。"""


def _git(root, *arguments, timeout=5) -> str | None:
    """執行 git 並回傳去除尾端換行的輸出；失敗時回傳 None。"""
    try:
        result = subprocess.run(
            ['git', '-C', str(root), *arguments],
            capture_output=True, text=True, timeout=timeout, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip()


def git_version(root) -> WorkerVersion | None:
    """以 git 查詢 commit 與 scripts／schemas 的未提交變更。

    Args:
        root: git 工作樹內的任一目錄。

    Returns:
        WorkerVersion；不是 git 工作樹時回傳 None。"""
    top = _git(root, 'rev-parse', '--show-toplevel')
    if not top:
        return None
    commit = _git(top, 'rev-parse', 'HEAD')
    if not commit:
        return None
    status = _git(top, 'status', '--porcelain', '--', 'scripts', 'schemas')
    version: WorkerVersion = {'commit': commit, 'dirty': bool(status),
                              'built_at': None, 'source': 'git'}
    return version


def read_version(path) -> WorkerVersion:
    """讀取 version.json，否則以 path 所屬 git 工作樹推導版本。

    Args:
        path: 部署目錄（含 version.json）或開發目錄（scripts/）。

    Returns:
        WorkerVersion；無法判定時 commit 為 None、source 為 unknown。"""
    base = Path(path)
    try:
        data = json.loads((base / 'version.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = None
    if isinstance(data, dict) and data.get('commit'):
        return {'commit': str(data['commit']), 'dirty': data.get('dirty'),
                'built_at': data.get('built_at'), 'source': str(data.get('source') or 'bundle')}
    derived = git_version(base)
    if derived:
        return derived
    return {'commit': None, 'dirty': None, 'built_at': None, 'source': 'unknown'}


def write_version(destination, root):
    """為打包產物寫入 version.json，讓部署端能回報實際版本。

    Args:
        destination: 打包內容的根目錄，會在其下建立 version.json。
        root: 來源 git 工作樹。

    Raises:
        SystemExit: 無法從 git 取得 commit 時拒絕產生沒有識別的版本檔。"""
    version = git_version(root)
    if version is None:
        raise SystemExit('無法從 git 取得版本；請在 git 工作樹內打包。')
    version.update(built_at=datetime.now(timezone.utc).isoformat(), source='bundle')
    target = Path(destination) / 'version.json'
    target.write_text(json.dumps(version, indent=2) + '\n', encoding='utf-8')
    return version


def main():
    """CLI：為打包目錄寫入 version.json。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', type=Path, metavar='DIRECTORY', required=True,
                        help='打包內容的根目錄')
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1],
                        help='來源 git 工作樹，預設為 repo 根目錄')
    args = parser.parse_args()
    version = write_version(args.write, args.root)
    print(json.dumps(version, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
