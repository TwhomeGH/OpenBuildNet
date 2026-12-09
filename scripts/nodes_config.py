"""節點清單設定；dashboard、批次 status 與 deploy 共用同一份 config。"""
from datetime import datetime
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'config' / 'dashboard.toml'
ALIAS = re.compile(r'[a-zA-Z0-9_][a-zA-Z0-9_.@-]*')


def load_peers(path=CONFIG):
    """讀取設定檔中的 SSH 別名。

    Args:
        path: TOML 設定檔；`peers` 必須是字串陣列。

    Returns:
        別名清單；檔案不存在時為空。

    Raises:
        OSError: 檔案存在但無法讀取。
        ValueError: `peers` 型別錯誤或 TOML 無法解析。"""
    path = Path(path)
    if not path.exists():
        return []
    data = tomllib.loads(path.read_text(encoding='utf-8'))
    peers = data.get('peers', [])
    if not isinstance(peers, list) or any(not isinstance(peer, str) for peer in peers):
        raise ValueError('peers 必須是字串陣列')
    return peers


def load_host(path=CONFIG):
    """讀取 dashboard 的綁定位址設定。

    Args:
        path: TOML 設定檔；`host` 可省略，表示使用 loopback 預設。

    Returns:
        綁定位址；未設定時為 None。

    Raises:
        OSError: 檔案存在但無法讀取。
        ValueError: `host` 不是非空字串或 TOML 無法解析。"""
    path = Path(path)
    if not path.exists():
        return None
    data = tomllib.loads(path.read_text(encoding='utf-8'))
    host = data.get('host')
    if host is None:
        return None
    if not isinstance(host, str) or not host.strip():
        raise ValueError('host 必須是非空字串')
    return host.strip()


def resolve_host(cli_host=None, config=CONFIG):
    """決定 dashboard 綁定位址；CLI 明確指定時覆寫設定檔。

    Args:
        cli_host: `--host` 提供的位址；None 表示未指定。
        config: 設定檔路徑。

    Returns:
        (綁定位址, 來源說明)。"""
    if cli_host:
        return cli_host, '--host'
    host = load_host(config)
    if host:
        return host, _display_path(config)
    return '127.0.0.1', '預設 loopback'


def load_maintenance(path=CONFIG):
    """讀取節點維護設定。

    `[maintenance]` 的鍵是 SSH 別名，值可以是 true（無期限）或帶時區的
    ISO 8601 到期時間。到期後 dashboard 會自動恢復探測。

    Args:
        path: TOML 設定檔。

    Returns:
        別名到到期時間的映射；true 映射為 None。false 或不存在的節點不納入。

    Raises:
        OSError: 檔案存在但無法讀取。
        ValueError: 維護表型別錯誤、別名格式不符，或時間缺少時區。"""
    path = Path(path)
    if not path.exists():
        return {}
    data = tomllib.loads(path.read_text(encoding='utf-8'))
    table = data.get('maintenance', {})
    if not isinstance(table, dict):
        raise ValueError('maintenance 必須是 [maintenance] 表，別名為鍵')
    result = {}
    for peer, value in table.items():
        if not ALIAS.fullmatch(peer):
            raise ValueError(f'invalid maintenance SSH alias: {peer!r}')
        if value is False:
            continue
        if value is True:
            result[peer] = None
            continue
        if not isinstance(value, str):
            raise ValueError(f'maintenance.{peer} 必須是 true 或 ISO 8601 字串')
        try:
            until = datetime.fromisoformat(value)
        except ValueError as error:
            raise ValueError(f'maintenance.{peer} 不是有效的 ISO 8601 時間：{value!r}') from error
        if until.tzinfo is None:
            raise ValueError(f'maintenance.{peer} 必須包含時區，例如 +08:00')
        result[peer] = until
    return result




def _display_path(path):
    """盡量以專案相對路徑顯示設定檔位置。"""
    try:
        return str(Path(path).relative_to(ROOT))
    except ValueError:
        return str(path)


def resolve_peers(cli_peers=None, no_peers=False, config=CONFIG):
    """決定儀表板要監控的 SSH 別名；CLI 明確指定時覆寫設定檔。

    Args:
        cli_peers: `--peer` 提供的別名；None 表示未指定。
        no_peers: 是否只顯示本機。
        config: 設定檔路徑。

    Returns:
        (別名清單, 來源說明)。"""
    if no_peers:
        return [], '--no-peers'
    if cli_peers is not None:
        return list(cli_peers), '--peer'
    return load_peers(config), _display_path(config)


def validate_aliases(peers, *, source='設定'):
    """驗證 SSH 別名格式，回傳原清單。

    Raises:
        ValueError: 任一別名格式不符。"""
    for peer in peers:
        if not ALIAS.fullmatch(peer):
            raise ValueError(f'invalid SSH alias: {peer!r}（來源：{source}）')
    return list(peers)


def command_peers(peer=None, all_peers=False, config=CONFIG):
    """批次命令的節點選擇：`--all` 讀設定檔，否則使用單一 peer。

    Args:
        peer: 單一節點別名。
        all_peers: 是否使用設定檔全部節點。
        config: 設定檔路徑。

    Returns:
        驗證後的別名清單。

    Raises:
        ValueError: 參數衝突、沒有節點，或別名格式不符。"""
    if all_peers:
        if peer:
            raise ValueError('--all 不能同時指定 peer')
        peers = load_peers(config)
        if not peers:
            raise ValueError(f'{_display_path(config)} 沒有 peers')
        return validate_aliases(peers, source=_display_path(config))
    if not peer:
        raise ValueError('需要 peer 或 --all')
    return validate_aliases([peer], source='--peer')
