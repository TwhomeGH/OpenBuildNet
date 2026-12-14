"""讀取執行中程式的版本；部署目錄優先使用 version.json，開發目錄回退到 git。"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import TypedDict

PROTOCOL_VERSION = 1
"""worker 接收端協定版本；manifest 與 diagnostics 共用。"""

FEATURES = ('capabilities', 'diagnostics', 'history', 'submit', 'cleanup_pending')
"""此版本提供的操作與行為；順序固定以便版本檔比較。"""

WORKER_FILES = ('openbuildnet.py', 'openbuildnet_peer.py', 'worker_history.py',
                'worker_events.py', 'bounded_process.py', 'version_info.py',
                'nodes_config.py', 'authorized_receiver.py', 'build_authorization.py',
                'contract_validation.py')
"""worker payload 的程式檔；部署清單與本機內容雜湊共用這份定義。"""


class WorkerVersion(TypedDict):
    """worker 回報的程式版本；缺少 version.json 且無 git 時為 unknown。"""

    commit: str | None
    """完整 git commit；無法判定時為 None。"""

    dirty: bool | None
    """worker 打包的程式或 schemas 是否含未提交變更；無法判定時為 None。"""

    built_at: str | None
    """打包時間（UTC ISO 8601）；直接讀 git 的開發目錄為 None。"""

    source: str
    """bundle（部署的 version.json）、git（開發目錄）或 unknown。"""

    release_id: str | None
    """manifest 的不可變版本識別；舊 bundle 或開發目錄為 None。"""

    content_sha256: str | None
    """worker 程式與 schemas 的內容 SHA-256；不含文件、Web 與本機工具。"""

    protocol_version: int | None
    """worker 協定版本；舊 bundle 未回報時為 None。"""

    features: list[str]
    """此版本提供的操作與行為；舊 bundle 為空清單。"""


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


def source_digest(root) -> str:
    """計算 worker 程式與 schemas 的穩定 SHA-256。

    檔案路徑與內容都納入；排序固定，因此同一份內容在不同機器得到相同結果。
    文件、Web 與只在本機使用的工具不在此集合內，不會讓 worker 被視為落後。

    Args:
        root: repo 根目錄，內含 scripts 與 schemas。

    Returns:
        小寫十六進位 SHA-256。"""
    root = Path(root)
    files = [root / 'scripts' / name for name in WORKER_FILES]
    files += [path for path in (root / 'schemas').rglob('*') if path.is_file()]
    digest = hashlib.sha256()
    for path in sorted(files, key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode('utf-8') + b'\0')
        digest.update(path.read_bytes() + b'\0')
    return digest.hexdigest()


def git_version(root) -> WorkerVersion | None:
    """以 git 查詢 commit 與 worker 打包範圍內的未提交變更。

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
    paths = [f'scripts/{name}' for name in WORKER_FILES]
    status = _git(top, 'status', '--porcelain', '--untracked-files=all', '--', *paths, 'schemas')
    if status is None:
        return None
    try:
        content = source_digest(top)
    except OSError:
        content = None
    version: WorkerVersion = {
        'commit': commit, 'dirty': bool(status), 'built_at': None, 'source': 'git',
        'release_id': None, 'content_sha256': content,
        'protocol_version': PROTOCOL_VERSION, 'features': list(FEATURES),
    }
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
        features = data.get('features')
        protocol = data.get('protocol_version')
        return {'commit': str(data['commit']), 'dirty': data.get('dirty'),
                'built_at': data.get('built_at'), 'source': str(data.get('source') or 'bundle'),
                'release_id': data.get('release_id'),
                'content_sha256': data.get('content_sha256'),
                'protocol_version': protocol if isinstance(protocol, int) else None,
                'features': list(features) if isinstance(features, list) else []}
    derived = git_version(base)
    if derived:
        return derived
    return {'commit': None, 'dirty': None, 'built_at': None, 'source': 'unknown',
            'release_id': None, 'content_sha256': None,
            'protocol_version': None, 'features': []}


def write_version(destination, root, *, release_id=None, content_sha256=None):
    """為打包產物寫入 version.json，讓部署端能回報實際版本與 manifest 識別。

    Args:
        destination: 打包內容的根目錄，會在其下建立 version.json。
        root: 來源 git 工作樹。
        release_id: manifest 的不可變版本識別。
        content_sha256: 打包內容的 SHA-256。

    Raises:
        SystemExit: 無法從 git 取得 commit 時拒絕產生沒有識別的版本檔。"""
    version = git_version(root)
    if version is None:
        raise SystemExit('無法從 git 取得版本；請在 git 工作樹內打包。')
    version.update(built_at=datetime.now(timezone.utc).isoformat(), source='bundle',
                   release_id=release_id, content_sha256=content_sha256,
                   protocol_version=PROTOCOL_VERSION, features=list(FEATURES))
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
