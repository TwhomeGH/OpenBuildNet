"""本機唯讀 dashboard：任務索引、產物串流與本機／SSH worker 診斷。"""
import argparse
from datetime import datetime, timedelta, timezone
from email.utils import formatdate
import hmac
import html
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, TypedDict
from urllib.parse import parse_qs, urlparse

import psutil
import openbuildnet
from nodes_config import (CONFIG, load_maintenance, load_peers, resolve_host,
                          resolve_peers, validate_aliases)
from openbuildnet_peer import RECEIVE_COMMAND
from dashboard_data import TaskIndex
from ipad_preview import PreviewInbox
from macos_probe import MAC_PEER
from worker_history import SCHEMA as HISTORY_SCHEMA
from version_info import FEATURES, PROTOCOL_VERSION, WorkerVersion, read_version

ROOT = Path(__file__).resolve().parents[1]

LOOPBACK_HOSTS = ('127.0.0.1', '::1', 'localhost')
"""不需要 token 的綁定位址；其他位址一律要求 token。"""

TOKEN_ENV = 'OPENBUILDNET_DASHBOARD_TOKEN'
"""LAN 存取共用的單一 token 環境變數。"""

_TOKEN_FILE = ROOT / 'data' / 'dashboard-token'  # LAN token；Git 忽略的本機檔案。

MAINTENANCE_FILE = ROOT / 'data' / 'peer-maintenance.json'
"""Web 維護切換的 runtime override；Git 忽略。"""

TOKEN_COOKIE = 'obn_token'
"""LAN 授權 cookie 名稱。"""

TOKEN_MAX_AGE = 60 * 60 * 24 * 365
"""cookie 保留一年；瀏覽器重啟不應讓平板失去存取。"""

AUDIT_LOG = ROOT / 'data' / 'logs' / 'dashboard-audit.ndjson'
"""預設安全事件 JSONL；正式 dashboard 使用帶 port 的檔名，避免測試實例污染。"""

AUDIT_MAX_BYTES = 1_048_576
"""單一 audit 檔上限 1 MiB。"""

AUDIT_BACKUPS = 5
"""最多保留 5 份輪替備份，總量約 6 MiB。"""


def audit_log_path(port: int) -> Path:
    """回傳指定 dashboard 連接埠的安全事件檔，讓多實例各自保留紀錄。"""
    return ROOT / 'data' / 'logs' / f'dashboard-audit-{port}.ndjson'



class AuditLog:
    """安全事件 JSONL 日誌，支援大小輪替與最近登入查詢。

    只記錄結構化欄位；呼叫端不得傳入 token、cookie、query string 或 request
    body。寫入失敗不影響請求，只印到 stderr。
    """

    def __init__(self, path=AUDIT_LOG, max_bytes=AUDIT_MAX_BYTES, backups=AUDIT_BACKUPS):
        """建立日誌；檔案在第一次事件時才建立。

        Args:
            path: 目前日誌檔位置。
            max_bytes: 超過此大小就輪替。
            backups: 保留的輪替檔數量。
        """
        self.path = Path(path)
        self.max_bytes = max_bytes
        self.backups = backups
        self.lock = threading.Lock()

    def _rotate_locked(self):
        """在鎖內輪替：移除最舊檔、依序搬移、目前檔改成 .1。"""
        oldest = self.path.with_name(f'{self.path.name}.{self.backups}')
        if oldest.exists():
            oldest.unlink()
        for index in range(self.backups - 1, 0, -1):
            source = self.path.with_name(f'{self.path.name}.{index}')
            target = self.path.with_name(f'{self.path.name}.{index + 1}')
            if source.exists():
                os.replace(source, target)
        if self.path.exists():
            os.replace(self.path, self.path.with_name(f'{self.path.name}.1'))

    def record(self, event, outcome, source_ip, path='', detail='', user_agent=''):
        """追加一筆安全事件；失敗時只回報 stderr，不影響目前請求。

        Args:
            event: login、unauthorized、host_rejected 或 token_rotate。
            outcome: success 或 failure。
            source_ip: 直接 TCP client address。
            path: 不含 query 的路徑。
            detail: 固定的短原因，不可放 token 或請求內容。
            user_agent: 瀏覽器 User-Agent，會截斷至 160 字元。
        """
        payload = {
            'ts': datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'),
            'event': event,
            'outcome': outcome,
            'source_ip': source_ip,
        }
        if path:
            payload['path'] = path.split('?', 1)[0]
        if detail:
            payload['detail'] = detail
        if user_agent:
            payload['user_agent'] = user_agent[:160]
        line = json.dumps(payload, ensure_ascii=False, separators=(',', ':')) + '\n'
        try:
            with self.lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                size = self.path.stat().st_size if self.path.exists() else 0
                if size and size + len(line.encode('utf-8')) > self.max_bytes:
                    self._rotate_locked()
                with self.path.open('a', encoding='utf-8') as stream:
                    stream.write(line)
        except OSError as error:
            print(f'audit log error: {error}', file=sys.stderr)

    def recent_logins(self, limit=5):
        """回傳最近幾筆登入事件，從目前檔與輪替備份由新到舊讀取。"""
        found = []
        files = [self.path] + [
            self.path.with_name(f'{self.path.name}.{index}')
            for index in range(1, self.backups + 1)
        ]
        with self.lock:
            for file in files:
                try:
                    lines = file.read_text(encoding='utf-8').splitlines()
                except (OSError, ValueError):
                    continue
                for line in reversed(lines):
                    try:
                        payload = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(payload, dict) or payload.get('event') != 'login':
                        continue
                    found.append({
                        'ts': payload.get('ts', ''),
                        'outcome': payload.get('outcome', ''),
                        'source_ip': payload.get('source_ip', ''),
                    })
                    if len(found) >= limit:
                        return found
        return found



def token_cookie(token: str) -> str:
    """建立 HttpOnly、SameSite=Lax 的持久 cookie。

    Lax 讓從其他 App／書籤開啟的頂層導覽仍會帶 cookie；POST 輪替仍有
    Host／Origin 檢查。token 遺失時可從 /login 重新輸入。
    """
    cookie = SimpleCookie()
    cookie[TOKEN_COOKIE] = token
    morsel = cookie[TOKEN_COOKIE]
    morsel['httponly'] = True
    morsel['samesite'] = 'Lax'
    morsel['path'] = '/'
    morsel['max-age'] = TOKEN_MAX_AGE
    # 同時提供 Expires，讓不支援 Max-Age 的瀏覽器仍保留；Priority 降低被淘汰機率。
    morsel['expires'] = formatdate(time.time() + TOKEN_MAX_AGE, usegmt=True)
    return morsel.OutputString() + '; Priority=High'


def login_page(error: str = '') -> str:
    """讀取登入頁並插入錯誤訊息；頁面不使用外部資源。"""
    try:
        template = (ROOT / 'web' / 'login.html').read_text(encoding='utf-8')
    except OSError:
        template = (
            '<!doctype html><html lang="zh-Hant"><meta charset="utf-8">'
            '<title>OpenBuildNet · 解鎖</title><body>'
            '<form method="post" action="/login"><input name="token" type="password" required>'
            '<button>解鎖</button></form><!--ERROR--></body></html>'
        )
    message = f'<p class="error">{html.escape(error)}</p>' if error else ''
    return template.replace('<!--ERROR-->', message)




SAMPLE_SECONDS = 15
"""worker 診斷的取樣週期；前端依 next_check_at 顯示下次取樣時間。"""

RETRY_MAX_SECONDS = 300
"""連續失敗的最長退避間隔；機器恢復後最多 5 分鐘內會再探測。"""

SSH_TIMEOUT_SECONDS = 12
"""單次 worker 診斷的等待上限；逾時視為本次取樣失敗。"""
HISTORY_CACHE_SECONDS = 60
"""worker 歷史查詢快取秒數；避免每次畫面刷新都啟動 SSH。"""


def retry_delay(failures):
    """依連續失敗次數回傳退避秒數：30、60、120、240、300 秒。

    Args:
        failures: 連續失敗次數，至少為 1。

    Returns:
        下一次探測前的等待秒數。"""
    exponent = min(max(failures, 1), 5)
    return min(RETRY_MAX_SECONDS, SAMPLE_SECONDS * 2 ** exponent)


def describe_probe_error(error):
    """把常見的探測例外轉成可操作的短原因。

    Args:
        error: peer_diagnostics 拋出的例外。

    Returns:
        不含 token 或完整命令列的錯誤說明。"""
    if isinstance(error, subprocess.TimeoutExpired):
        return f'SSH 診斷逾時（{SSH_TIMEOUT_SECONDS} 秒）'
    if isinstance(error, subprocess.CalledProcessError):
        return f'SSH 診斷失敗（exit {error.returncode}）'
    if isinstance(error, OSError):
        return f'SSH 執行失敗（{type(error).__name__}）'
    if isinstance(error, ValueError):
        return 'worker 診斷回覆格式錯誤'
    return f'{type(error).__name__}: 取樣失敗'


def describe_history_error(error):
    """把 history 查詢例外轉成不含主機或命令列的可讀訊息。"""
    if isinstance(error, subprocess.TimeoutExpired):
        return f'歷史查詢逾時（{SSH_TIMEOUT_SECONDS} 秒）'
    if isinstance(error, subprocess.CalledProcessError):
        return f'歷史查詢失敗（exit {error.returncode}）'
    if isinstance(error, OSError):
        return f'SSH 執行失敗（{type(error).__name__}）'
    if isinstance(error, ValueError):
        return 'worker 歷史回覆格式錯誤或不支援 history'
    return f'{type(error).__name__}: 歷史查詢失敗'


class PeerStatus(TypedDict):
    """單一 worker 的取樣狀態，直接序列化為 /api/status 的 peers 內容。

    時間欄位皆為 UTC ISO 8601。失敗時保留 data 與 last_success，
    讓畫面能同時呈現最後有效讀值與失敗持續時間。
    """

    state: str
    """pending、online、unknown（最近一次失敗）或 maintenance（設定為維護）。"""

    checking: bool
    """是否正在取樣；慢查詢期間前端顯示取樣中，不當成失敗。"""

    checked_at: str | None
    """本次取樣開始時間；失敗時仍會更新，代表最後嘗試時間。"""

    next_check_at: str | None
    """下次排定取樣或重試時間；失敗時依指數退避延後。"""

    last_success: str | None
    """最後一次成功取樣時間；失敗或維護時不變。"""

    failures: int
    """連續失敗次數；成功後歸零，維護期間也歸零。"""

    error: str | None
    """最近一次取樣失敗原因；成功或進入維護後清除。"""

    maintenance_until: str | None
    """維護到期時間；None 表示目前不在維護。"""

    data: dict[str, Any] | None
    """worker 診斷回覆原文；失敗或維護時保留最後有效內容。"""


class RecentLogin(TypedDict):
    """最近登入事件；已授權來源可見。"""

    ts: str
    """事件時間（UTC ISO 8601）。"""

    outcome: str
    """success 或 failure。"""

    source_ip: str
    """直接連線來源位址。"""


class ServerInfo(TypedDict):
    """dashboard process 的識別與版本，供判斷是否需要重啟。"""

    pid: int
    """dashboard process ID。"""

    started_at: str
    """process 啟動時間（UTC ISO 8601）。"""

    port: int
    """HTTP 連接埠。"""

    python: str
    """執行 dashboard 的 Python 版本。"""

    executable: str
    """實際使用的 Python 執行檔。"""

    script: str
    """dashboard.py 的實際路徑。"""

    version_at_start: WorkerVersion
    """啟動時讀到的本機版本。"""

    version_on_disk: WorkerVersion
    """目前磁碟上的本機版本，每 30 秒重新檢查。"""

    host: str
    """畫面上顯示的存取位址；綁定 0.0.0.0 時使用區網 IP。"""

    lan: bool
    """是否綁定非 loopback；LAN 存取需要 token。"""

    protocol_version: int
    """dashboard 支援的 worker 協定版本。"""

    features: list[str]
    """dashboard 目前支援的 peer 功能。"""

    lan_url: str | None
    """LAN 首次連線網址（含 token）；只回給 loopback 請求，其他來源為 None。"""

    token_managed: bool
    """token 是否由 dashboard 的檔案管理；True 時頁面可重新產生。"""

    recent_logins: list[RecentLogin] | None
    """最近 5 次登入（成功與失敗）；已授權來源可見。"""


class StatusSnapshot(TypedDict):
    """唯讀頁面使用的本機與 worker 快照。"""

    server: ServerInfo
    """dashboard 自身的 process 與版本。"""

    sample_seconds: int
    """worker 診斷的取樣週期（秒）。"""

    local: dict[str, Any] | None
    """本機量測讀值；背景執行緒每秒更新。"""

    peers: dict[str, PeerStatus]
    """以 SSH 別名為鍵的 worker 狀態。"""

    local_version: WorkerVersion
    """本機 dashboard 讀取的程式版本，用來與 worker 回報值比對。"""


def build_aliases(path=None):
    """僅讀取本機 SSH 設定明列的建構主機，不解析萬用字元或受限派工帳號。"""
    path = path or Path.home() / '.ssh' / 'config'
    try:
        lines = path.read_text(encoding='utf-8-sig').splitlines()
    except (OSError, UnicodeError):
        return []
    names = []
    for line in lines:
        parts = line.partition('#')[0].replace('=', ' ', 1).split()
        if parts and parts[0].lower() == 'host':
            for name in parts[1:]:
                if (re.fullmatch(r'build-[a-zA-Z0-9_.-]+', name)
                        and not name.endswith('-authorized') and name not in names):
                    names.append(name)
    return names


def mac_diagnostics():
    """使用原生唯讀指令確認 macOS，無須遠端安裝 Docker worker。"""
    command = ('set -e; test "$(uname -s)" = Darwin; sw_vers -productVersion; uname -m; '
               'sysctl -n hw.logicalcpu; sysctl -n hw.memsize; sysctl -n vm.loadavg; '
               'df -k /System/Volumes/Data | tail -1')
    result = subprocess.run(
        ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
         '-o', 'ConnectTimeout=5', '--', MAC_PEER, command],
        capture_output=True, timeout=SSH_TIMEOUT_SECONDS, check=True, text=True)
    version, arch, cpus, memory, loads, disk = result.stdout.strip().splitlines()
    return dict(native='macOS', os_version=version, architecture=arch, cpu_count=int(cpus),
                memory_total=int(memory), load_1m=float(loads.strip('{} ').split()[0]),
                disk_free=int(disk.split()[3]) * 1024,
                admission={'accepting': False, 'reason': '專用 SSH 建構，未接通用佇列'})


def peer_diagnostics(peer):
    """向既有 SSH 別名查詢 worker 診斷，回傳已驗證的 JSON 物件。

    Args:
        peer: 已設定的 SSH 管理別名。

    Returns:
        接收端 diagnostics 回覆。

    Raises:
        ValueError: 回覆不是含 admission 的 JSON 物件。
        OSError, subprocess.SubprocessError: SSH 無法連線或查詢逾時。"""
    if peer == MAC_PEER:
        return mac_diagnostics()
    reply = subprocess.run(
        ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
         '-o', 'ConnectTimeout=5', '--', peer, RECEIVE_COMMAND],
        input=b'{"operation":"diagnostics"}', capture_output=True,
        timeout=SSH_TIMEOUT_SECONDS, check=True,
    )
    data = json.loads(reply.stdout)
    if not isinstance(data, dict) or 'admission' not in data:
        raise ValueError('診斷回覆缺少 admission')
    return data


def peer_history(peer, limit=20):
    """向既有 SSH 別名查詢有界 worker 派工歷史。

    Args:
        peer: 已設定的 SSH 管理別名。
        limit: 最近紀錄數，1～200。

    Returns:
        已驗證的 history 回覆。

    Raises:
        ValueError: 回覆不是目前的 worker-history schema。
        OSError, subprocess.SubprocessError: SSH 無法連線或查詢逾時。
    """
    if peer == MAC_PEER:
        raise ValueError('macOS 建構主機沒有 worker history')
    payload = json.dumps({'operation': 'history', 'limit': limit}).encode('utf-8')
    reply = subprocess.run(
        ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
         '-o', 'ConnectTimeout=5', '--', peer, RECEIVE_COMMAND],
        input=payload, capture_output=True, timeout=SSH_TIMEOUT_SECONDS, check=True,
    )
    data = json.loads(reply.stdout)
    if (not isinstance(data, dict) or data.get('schema') != HISTORY_SCHEMA
            or not isinstance(data.get('total'), int)):
        raise ValueError('history 回覆缺少 worker-history schema')
    return data


def load_or_create_token(path=_TOKEN_FILE):
    """讀取既有 token；不存在時產生一組並以 0600 寫入。

    Args:
        path: token 檔案位置。

    Returns:
        可直接放入 cookie 或查詢參數的 token 字串。"""
    try:
        existing = path.read_text(encoding='utf-8').strip()
    except FileNotFoundError:
        existing = ''
    if existing:
        return existing
    token = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        # 另一個實例先建立了檔案，沿用它的內容。
        return path.read_text(encoding='utf-8').strip()
    with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
        stream.write(token + '\n')
    return token


def write_token(token, path=_TOKEN_FILE):
    """以原子替換寫入 token 檔，避免讀取端看到半寫入內容。

    Args:
        token: 新的共享 token。
        path: token 檔案位置。

    Raises:
        OSError: 目錄或檔案無法寫入。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.dashboard-token.', dir=str(path.parent))
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            stream.write(token + '\n')
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def parse_maintenance_until(value):
    """解析維護到期時間；None 表示無期限。

    Args:
        value: ISO 8601 字串或 None。

    Returns:
        timezone-aware datetime 或 None。

    Raises:
        ValueError: 格式錯誤或缺少時區。"""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError('until 必須是 ISO 8601 字串或 null')
    try:
        until = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f'until 不是有效的 ISO 8601 時間：{value!r}') from error
    if until.tzinfo is None:
        raise ValueError('until 必須包含時區，例如 +08:00')
    return until


def load_maintenance_overrides(path=MAINTENANCE_FILE):
    """讀取 Web 維護切換的 runtime override。

    Args:
        path: JSON 檔位置；不存在時視為沒有 override。

    Returns:
        別名到 {'enabled': bool, 'until': datetime | None} 的映射。

    Raises:
        OSError: 檔案無法讀取。
        ValueError: JSON 或欄位格式錯誤。"""
    path = Path(path)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError('維護 override 必須是 JSON 物件')
    result = {}
    for peer, value in data.items():
        if not isinstance(peer, str) or not peer:
            raise ValueError('維護 override 的節點名稱必須是非空字串')
        if not isinstance(value, dict) or not isinstance(value.get('enabled'), bool):
            raise ValueError(f'維護 override.{peer}.enabled 必須是布林值')
        result[peer] = {
            'enabled': value['enabled'],
            'until': parse_maintenance_until(value.get('until')),
        }
    return result


def write_maintenance_overrides(overrides, path=MAINTENANCE_FILE):
    """以原子替換寫入維護 override，避免讀取端看到半寫入內容。

    Args:
        overrides: load_maintenance_overrides 的格式。
        path: JSON 檔位置。

    Raises:
        OSError: 無法寫入。"""
    payload = {
        peer: {
            'enabled': value['enabled'],
            'until': value['until'].isoformat() if value['until'] else None,
        }
        for peer, value in overrides.items()
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(
        prefix='.peer-maintenance.', dir=str(path.parent))
    try:
        with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def merge_maintenance(config_maintenance, overrides):
    """合併設定預設與 Web override；override 對同一節點優先。

    Args:
        config_maintenance: config 的別名到到期時間映射。
        overrides: Web runtime override。

    Returns:
        實際提供給 Monitor 的別名到到期時間映射。"""
    result = dict(config_maintenance)
    for peer, value in overrides.items():
        if value['enabled']:
            result[peer] = value['until']
        else:
            result.pop(peer, None)
    return result


def rotate_token(server):
    """產生新 token、寫入檔案並更新執行中的服務設定。

    Why: 憑證輪替要立即讓其他裝置失效，不必重啟 dashboard；先寫檔成功
    才切換記憶體中的值，避免檔案與實際接受的值不一致。

    Args:
        server: 具有 token、lan、token_managed、base_url 與 token_lock 的伺服器。

    Returns:
        新的 token 字串。

    Raises:
        OSError: token 檔無法寫入；此時舊 token 仍有效。"""
    token = secrets.token_urlsafe(32)
    write_token(token)
    with server.token_lock:
        server.token = token
        server.lan_url = f'{server.base_url}/?token={token}' if server.lan else None
        if hasattr(server, 'previews'):
            server.previews.revoke()
    return token


def _ipv4_addresses():
    """列出本機 IPv4 位址；psutil 不可用時回傳空集合。"""
    try:
        entries = psutil.net_if_addrs().values()
    except (OSError, AttributeError):
        return set()
    return {entry.address for group in entries for entry in group
            if entry.family == socket.AF_INET}


def _outbound_ipv4():
    """以預設路由取得主要對外 IPv4；不實際送出封包。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 80))  # TEST-NET-1，只查路由。
            return probe.getsockname()[0]
    except OSError:
        return None


def display_host(bind_host):
    """決定畫面上顯示的存取位址；綁定 0.0.0.0 時優先用預設路由 IP。"""
    if bind_host in LOOPBACK_HOSTS:
        return '127.0.0.1'
    if bind_host not in ('0.0.0.0', '::'):
        return bind_host
    return _outbound_ipv4() or next(
        (address for address in sorted(_ipv4_addresses())
         if not address.startswith('127.')), '127.0.0.1')


def allowed_hosts(bind_host, port):
    """建立 Host 標頭白名單；只放實際綁定位址與本機名稱，不用萬用字元。"""
    names = {'127.0.0.1', 'localhost', '[::1]'}
    if bind_host not in ('0.0.0.0', '::'):
        names.add(bind_host)
    try:
        names.add(socket.gethostname())
    except OSError:
        pass
    names.update(_ipv4_addresses())
    return {f'{name}:{port}' for name in names}


def is_loopback(address):
    """判斷連線來源是否為 loopback，含 IPv4-mapped IPv6。"""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_loopback


class Monitor:
    """背景取樣本機與明確設定的 SSH 節點，失聯時保留最後有效資料。"""

    def __init__(self, peers, port=None, host='127.0.0.1', lan=False, maintenance=None, discover=False):
        """建立快照容器；取樣與磁碟版本檢查由 run() 的單一背景執行緒推進。

        Args:
            peers: SSH 管理別名清單。
            port: dashboard 連接埠。
            host: 畫面顯示位址。
            lan: 是否為 LAN 模式。
            maintenance: 別名到到期時間的映射；None 表示無期限，日期為到期時間。
        """
        self.fixed_peers = list(peers)
        self.discover = discover
        self.peers = list(dict.fromkeys([*peers, *(build_aliases() if discover else [])]))
        self.lock = threading.Lock()
        self.maintenance = dict(maintenance or {})
        started = read_version(ROOT / 'scripts')
        self.snapshot: StatusSnapshot = {
            'server': {'pid': os.getpid(),
                       'started_at': datetime.now(timezone.utc).isoformat(),
                       'port': port or 0,
                       'host': host,
                       'lan': lan,
                       'protocol_version': PROTOCOL_VERSION,
                       'features': list(FEATURES),
                       'lan_url': None,
                       'token_managed': False,
                       'recent_logins': None,
                       'python': sys.version.split()[0],
                       'executable': sys.executable,
                       'script': str(Path(__file__).resolve()),
                       'version_at_start': started,
                       'version_on_disk': started},
            'sample_seconds': SAMPLE_SECONDS,
            'local_version': started,
            'local': None,
            'peers': {peer: {'state': 'pending', 'checking': False, 'checked_at': None,
                             'next_check_at': None, 'last_success': None, 'failures': 0,
                             'error': None, 'maintenance_until': None, 'data': None}
                      for peer in self.peers},
        }
        self.stop = threading.Event()
        self.next_due: dict[str, float] = {peer: 0.0 for peer in self.peers}  # monotonic 截止點
        self.active: set[str] = set()  # 正在檢查的 peer，避免重複啟動
        self.version_checked = time.monotonic()
        self.apply_maintenance()

    def refresh_aliases(self):
        if not self.discover:
            return
        names = list(dict.fromkeys(self.fixed_peers + build_aliases()))
        with self.lock:
            nodes = self.snapshot['peers']
            for peer in list(nodes):
                if peer not in names and peer not in self.active:
                    del nodes[peer]
                    del self.next_due[peer]
            for peer in names:
                if peer not in nodes:
                    nodes[peer] = dict(state='pending', checking=False, checked_at=None, next_check_at=None,
                                       last_success=None, failures=0, error=None, maintenance_until=None, data=None)
                    self.next_due[peer] = 0.0
            self.peers = names

    def maintenance_active(self, peer, now=None):
        """回傳 peer 是否在維護中；None 表示無期限，日期為到期時間。"""
        if peer not in self.maintenance:
            return False
        until = self.maintenance[peer]
        if until is None:
            return True
        return (now or datetime.now(timezone.utc)) < until

    def apply_maintenance(self):
        """把設定中的維護狀態同步到快照；到期後恢復為等待取樣。"""
        now = datetime.now(timezone.utc)
        with self.lock:
            for peer in self.peers:
                state = self.snapshot['peers'][peer]
                active = self.maintenance_active(peer, now)
                if active:
                    until = self.maintenance[peer]
                    state.update(
                        state='maintenance',
                        checking=False,
                        next_check_at=None,
                        maintenance_until=until.isoformat() if until else None,
                        failures=0,
                        error=None,
                    )
                elif state['state'] == 'maintenance':
                    # 維護結束：保留最後有效資料，下一個排程立即重新探測。
                    state.update(state='pending', checking=False, checked_at=None,
                                 next_check_at=None, maintenance_until=None,
                                 failures=0, error=None)
                    self.next_due[peer] = 0.0

    def set_maintenance(self, peer, active, until=None):
        """由 Web 切換維護狀態；立即更新快照並重新排程。

        Args:
            peer: 已設定的 SSH 別名。
            active: True 表示暫停探測，False 表示恢復。
            until: 到期時間；None 表示無期限。

        Raises:
            KeyError: peer 不在目前監控清單。"""
        if peer not in self.peers:
            raise KeyError(peer)
        with self.lock:
            next_maintenance = dict(self.maintenance)
            if active:
                next_maintenance[peer] = until
            else:
                next_maintenance.pop(peer, None)
            self.maintenance = next_maintenance
        self.apply_maintenance()

    def run(self):
        """以單一背景執行緒取樣，不讓 HTTP 請求啟動 SSH 或堆積查詢。"""
        psutil.cpu_percent()
        last = time.monotonic()
        while not self.stop.wait(1):
            self.apply_maintenance()
            if time.monotonic() - self.version_checked > 30:
                self.refresh_aliases()
                on_disk = read_version(ROOT / 'scripts')
                with self.lock:
                    self.snapshot['server']['version_on_disk'] = on_disk
                self.version_checked = time.monotonic()
            now = datetime.now(timezone.utc).isoformat()
            memory, disk = psutil.virtual_memory(), psutil.disk_usage(str(ROOT))
            local = dict(name=socket.gethostname(), measured_at=now,
                         cpu_percent=psutil.cpu_percent(), interval_seconds=round(time.monotonic() - last, 2),
                         memory_total=memory.total, memory_available=memory.available,
                         disk_total=disk.total, disk_free=disk.free, source='psutil / 主機整體',
                         gpu=None, temperature=None)
            last = time.monotonic()
            with self.lock:
                self.snapshot['local'] = local
            self.submit_checks()

    def submit_checks(self):
        """為到期的 peer 各啟動一個 daemon 檢查，慢節點不阻塞其他人。"""
        self.apply_maintenance()
        now = time.monotonic()
        pending = []
        with self.lock:
            for peer in self.peers:
                if peer in self.active or self.maintenance_active(peer):
                    continue
                if now < self.next_due[peer]:
                    continue
                # 先佔用下一次排程，避免同一輪重複啟動。
                self.next_due[peer] = now + SAMPLE_SECONDS
                self.active.add(peer)
                pending.append(peer)
        for peer in pending:
            threading.Thread(target=self._check_and_release, args=(peer,),
                             name=f'peer-check-{peer}', daemon=True).start()
        return len(pending)

    def _check_and_release(self, peer):
        """執行一次檢查，結束後釋放 active 標記。"""
        try:
            self.check_peer(peer)
        finally:
            with self.lock:
                self.active.discard(peer)

    def check_peer(self, peer):
        """執行一次 worker 診斷，記錄排程、退避、連續失敗與最後有效時間。

        取樣開始前先寫入 checking 與 next_check_at，慢查詢期間仍可從
        GET /api/status 看到取樣中，而不是被當成失敗。失敗後依連續次數
        指數退避；設定為維護時不啟動 SSH。

        Args:
            peer: 已設定的 SSH 管理別名。"""
        if self.maintenance_active(peer):
            self.apply_maintenance()
            return
        checked = datetime.now(timezone.utc)
        with self.lock:
            state = self.snapshot['peers'][peer]
            state.update(checking=True, checked_at=checked.isoformat(),
                         next_check_at=(checked + timedelta(seconds=SAMPLE_SECONDS)).isoformat(),
                         maintenance_until=None)
        try:
            data = peer_diagnostics(peer)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            with self.lock:
                if self.maintenance_active(peer):
                    until = self.maintenance[peer]
                    state.update(state='maintenance', checking=False, next_check_at=None,
                                 maintenance_until=until.isoformat() if until else None,
                                 failures=0, error=None)
                    return
                failures = state['failures'] + 1
                delay = retry_delay(failures)
                state.update(
                    state='unknown',
                    checking=False,
                    error=describe_probe_error(error),
                    failures=failures,
                    next_check_at=(datetime.now(timezone.utc)
                                   + timedelta(seconds=delay)).isoformat(),
                )
                self.next_due[peer] = time.monotonic() + delay
        else:
            with self.lock:
                if self.maintenance_active(peer):
                    until = self.maintenance[peer]
                    state.update(state='maintenance', checking=False, next_check_at=None,
                                 maintenance_until=until.isoformat() if until else None,
                                 failures=0, error=None)
                    return
                now = datetime.now(timezone.utc)
                state.update(state='online', checking=False, data=data, error=None, failures=0,
                             last_success=now.isoformat(),
                             next_check_at=(now + timedelta(seconds=SAMPLE_SECONDS)).isoformat())
                self.next_due[peer] = time.monotonic() + SAMPLE_SECONDS

    def read(self) -> StatusSnapshot:
        """回傳快照；時間欄位讓前端標示資料是否過期與下次取樣。"""
        with self.lock:
            return json.loads(json.dumps(self.snapshot))


class DashboardServer(ThreadingHTTPServer):
    """唯讀 dashboard 伺服器；集中索引、監看器與存取控制設定。"""

    index: TaskIndex
    index_lock: threading.Lock
    monitor: Monitor
    token: str | None = None
    token_managed: bool = False
    lan: bool = False
    lan_url: str | None = None
    base_url: str = ''
    token_lock: threading.Lock
    allowed_hosts: set[str]
    trust_loopback: bool = True
    audit: AuditLog | None = None
    maintenance_file: Path = MAINTENANCE_FILE
    history_cache: dict[tuple[str, int], tuple[float, dict[str, Any]]]
    history_lock: threading.Lock

    def __init__(self, *args, **kwargs):
        self.previews = PreviewInbox(ROOT / 'data/runs/ipad-previews')
        self.history_cache = {}
        self.history_lock = threading.Lock()
        super().__init__(*args, **kwargs)

    def history_snapshot(self, peer, limit=20):
        """回傳 worker history；快取內的有效資料不重複啟動 SSH。"""
        key = (peer, limit)
        now = time.monotonic()
        with self.history_lock:
            cached = self.history_cache.get(key)
            if cached and now - cached[0] < HISTORY_CACHE_SECONDS:
                return cached[1]
        data = peer_history(peer, limit)
        with self.history_lock:
            self.history_cache[key] = (time.monotonic(), data)
        return data


class DashboardHandler(BaseHTTPRequestHandler):
    """只服務白名單 API／靜態資產；LAN 來源需 token，並支援影片 Range。"""

    server: DashboardServer  # type: ignore[override]

    def log_message(self, format, *args):
        """停用內建 access log；狀態由 /api/status 呈現。"""

    def handle_one_request(self):
        """客戶端中途關閉連線時安靜結束，不產生 traceback。"""
        try:
            super().handle_one_request()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def token_from_request(self) -> str | None:
        """依序從 Authorization、cookie、query 取出 token。"""
        header = self.headers.get('Authorization', '')
        if header.startswith('Bearer '):
            return header[7:].strip()
        cookies = SimpleCookie(self.headers.get('Cookie'))
        if 'obn_token' in cookies:
            return cookies['obn_token'].value
        return (parse_qs(urlparse(self.path).query).get('token') or [None])[0]

    def audit_event(self, event, outcome, path='', detail=''):
        """寫入安全事件；未設定 audit 時不做事，不影響請求。"""
        audit = getattr(self.server, 'audit', None)
        if not audit:
            return
        audit.record(
            event,
            outcome,
            self.client_address[0],
            path=path,
            detail=detail,
            user_agent=self.headers.get('User-Agent', ''),
        )

    def authorized(self):
        """loopback 免 token；其他來源必須與設定的 token 相符。"""
        if self.server.trust_loopback and is_loopback(self.client_address[0]):
            return True
        provided = self.token_from_request()
        if not provided or not self.server.token:
            return False
        return hmac.compare_digest(provided, self.server.token)

    def send_login(self, code=200, error=''):
        """送出 LAN 解鎖頁；頁面只接受表單，不讀取外部靜態資源。"""
        body = login_page(error).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header(
            'Content-Security-Policy',
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
            "base-uri 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def handle_login(self):
        """驗證登入表單；成功後設定持久 cookie 並導回首頁。"""
        length = int(self.headers.get('Content-Length') or 0)
        if length > 4096:
            self.send_error(413)
            return
        body = self.rfile.read(length).decode('utf-8', 'replace') if length else ''
        token = (parse_qs(body).get('token') or [''])[0]
        if not self.server.token or not token or not hmac.compare_digest(token, self.server.token):
            self.audit_event('login', 'failure', path='/login', detail='invalid_token')
            self.send_login(200, 'token 不正確，請重新確認。')
            return
        self.audit_event('login', 'success', path='/login', detail='form')
        self.headers_for(303, 'text/plain; charset=utf-8', 0)
        self.send_header('Location', '/?login=1')
        self.send_header('Set-Cookie', token_cookie(self.server.token))
        self.end_headers()

    def handle_maintenance(self):
        """由已授權用戶切換節點維護；只改 dashboard 狀態，不連線 worker。"""
        length = int(self.headers.get('Content-Length') or 0)
        if length > 4096:
            self.send_error(413)
            return
        try:
            payload = json.loads(self.rfile.read(length).decode('utf-8')) if length else {}
        except (UnicodeError, ValueError):
            self.audit_event('maintenance', 'failure', path='/api/maintenance',
                             detail='invalid_json')
            self.send_error(400, 'Bad Request', '需要 JSON 物件')
            return
        if not isinstance(payload, dict):
            self.audit_event('maintenance', 'failure', path='/api/maintenance',
                             detail='invalid_payload')
            self.send_error(400, 'Bad Request', '需要 JSON 物件')
            return
        peer = payload.get('peer')
        enabled = payload.get('enabled')
        if not isinstance(peer, str) or peer not in self.server.monitor.peers:
            self.audit_event('maintenance', 'failure', path='/api/maintenance',
                             detail='unknown_peer')
            self.send_error(400, 'Bad Request', '未設定的節點')
            return
        if not isinstance(enabled, bool):
            self.audit_event('maintenance', 'failure', path='/api/maintenance',
                             detail='invalid_enabled')
            self.send_error(400, 'Bad Request', 'enabled 必須是布林值')
            return
        try:
            until = parse_maintenance_until(payload.get('until')) if enabled else None
        except ValueError as error:
            self.audit_event('maintenance', 'failure', path='/api/maintenance',
                             detail='invalid_until')
            self.send_error(400, 'Bad Request', str(error))
            return
        if until is not None and until <= datetime.now(timezone.utc):
            self.audit_event('maintenance', 'failure', path='/api/maintenance',
                             detail='until_in_past')
            self.send_error(400, 'Bad Request', '維護到期時間必須在未來')
            return
        path = getattr(self.server, 'maintenance_file', MAINTENANCE_FILE)
        try:
            overrides = load_maintenance_overrides(path)
            overrides[peer] = {'enabled': enabled, 'until': until}
            write_maintenance_overrides(overrides, path)
        except (OSError, ValueError) as error:
            self.audit_event('maintenance', 'failure', path='/api/maintenance',
                             detail='write_failed')
            self.send_error(500, 'Maintenance write failed', str(error))
            return
        self.server.monitor.set_maintenance(peer, enabled, until)
        self.audit_event('maintenance', 'success', path='/api/maintenance',
                         detail='enable' if enabled else 'disable')
        peer_status = self.server.monitor.read()['peers'][peer]
        self.json_response({'peer': peer_status})

    def do_GET(self):
        """讀取任務／診斷或串流產物；拒絕任意路徑、第三方 Origin 與未授權來源。"""
        allowed = self.server.allowed_hosts
        origin = self.headers.get('Origin')
        parsed = urlparse(self.path)
        path = parsed.path
        token = (parse_qs(parsed.query).get('token') or [None])[0]
        if self.headers.get('Host') not in allowed or (origin and urlparse(origin).netloc not in allowed):
            self.audit_event('host_rejected', 'failure', path=path, detail='host_or_origin')
            self.send_error(403)
            return
        if path == '/login':
            if self.authorized():
                self.headers_for(303, 'text/plain; charset=utf-8', 0)
                self.send_header('Location', '/')
                self.end_headers()
            else:
                self.send_login()
            return
        if path == '/favicon.ico':
            # 瀏覽器會自動請求；沒有資產也不應記成未授權安全事件。
            self.send_response(204)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if not self.authorized():
            if path == '/':
                retry = (parse_qs(parsed.query).get('login') or [None])[0]
                if token:
                    self.audit_event('login', 'failure', path='/', detail='invalid_query_token')
                    error = '連結已失效，請重新輸入 token。'
                elif retry:
                    error = '登入成功，但瀏覽器沒有保留 cookie；請允許網站資料或關閉無痕模式後再試。'
                else:
                    error = ''
                self.send_login(200, error)
            else:
                self.audit_event('unauthorized', 'failure', path=path)
                self.send_error(401, 'Unauthorized', '需要存取 token')
            return
        if path == '/' and token and self.server.token and hmac.compare_digest(token, self.server.token):
            self.audit_event('login', 'success', path='/', detail='query_token')
            self.headers_for(303, 'text/plain; charset=utf-8', 0)
            self.send_header('Location', '/?login=1')
            self.send_header('Set-Cookie', token_cookie(token))
            self.end_headers()
            return
        try:
            if path == '/api/build-previews':
                self.json_response({'items': self.server.previews.recent(), 'lan': self.server.lan,
                                    'session_seconds': self.server.previews.session_seconds()})
            elif path == '/api/tasks':
                with self.server.index_lock:
                    result = self.server.index.scan()
                self.json_response(result)
            elif path == '/api/status':
                data = self.server.monitor.read()
                loopback = self.server.trust_loopback and is_loopback(self.client_address[0])
                audit = getattr(self.server, 'audit', None)
                # token 與 LAN 網址只回給 loopback；最近登入則給所有已授權來源，
                # 讓平常從 iPad 使用的人也能看到登入成功／失敗與來源。
                data['server']['lan_url'] = self.server.lan_url if loopback else None
                data['server']['token_managed'] = bool(loopback and self.server.token_managed)
                data['server']['recent_logins'] = audit.recent_logins(5) if audit else None
                self.json_response(data)
            elif match := re.fullmatch(r'/api/peers/([A-Za-z0-9_.@-]+)/history', path):
                peer = match.group(1)
                if peer not in self.server.monitor.peers:
                    self.json_response({'peer': peer, 'error': '未設定的節點'}, 404)
                else:
                    raw_limit = (parse_qs(parsed.query).get('limit') or ['20'])[0]
                    try:
                        limit = int(raw_limit)
                    except ValueError:
                        limit = 0
                    if not 1 <= limit <= 200:
                        self.json_response({'peer': peer, 'error': 'limit 必須是 1～200'}, 400)
                    else:
                        try:
                            self.json_response(self.server.history_snapshot(peer, limit))
                        except (OSError, ValueError, subprocess.SubprocessError) as error:
                            self.json_response({'peer': peer, 'error': describe_history_error(error)}, 502)
            elif match := re.fullmatch(r'/api/tasks/([0-9a-f]{32})(?:/files/([a-z]+))?', path):
                task_id, key = match.groups()
                with self.server.index_lock:
                    if key:
                        task = self.server.index.tasks.get(task_id)
                        file = task['files'].get(key) if task else None
                        file = self.server.index.allowed(file) if file else None
                        detail = None
                    else:
                        file = None
                        detail = self.server.index.detail(task_id)
                if key and file:
                    self.send_file(file, attachment=key not in ('video',))
                elif detail:
                    self.json_response(detail)
                else:
                    self.send_error(404)
            elif path in ('/', '/app.js', '/style.css') or re.fullmatch(
                r'/js/[a-z0-9_-]+\.js', path
            ):
                # 只放行頂層資產與 web/js/*.js；模組名稱限制字元，避免路徑跳脫。
                relative = 'index.html' if path == '/' else path.lstrip('/')
                cookie = None
                loopback = self.server.trust_loopback and is_loopback(self.client_address[0])
                if path == '/' and not loopback and self.server.token:
                    # 每次開首頁刷新 cookie 期限與 SameSite 設定。
                    cookie = token_cookie(self.server.token)
                self.send_file(ROOT / 'web' / relative, cookie=cookie)
            else:
                self.send_error(404)
        except (OSError, ValueError):
            self.send_error(404, 'File unavailable')

    def preview_request(self, issue):
        """僅接受小型 JSON。發碼需 Dashboard 授權，收件需專用一次性碼。"""
        self.close_connection = True
        inbox = self.server.previews
        code = self.headers.get('X-Preview-Code', '')
        if not self.server.lan:
            return self.send_error(409)
        peer = self.client_address[0]
        if not issue and not inbox.authorized(code, peer):
            return self.send_error(403)
        if self.headers.get_content_type() != 'application/json':
            return self.send_error(415)
        sizes = self.headers.get_all('Content-Length', [])
        if ('Transfer-Encoding' in self.headers or len(sizes) != 1
                or not re.fullmatch(r'[0-9]{1,5}', sizes[0]) or not 0 < int(sizes[0]) <= 4096):
            return self.send_error(413)
        try:
            self.connection.settimeout(5)
            raw = self.rfile.read(int(sizes[0]))
            if len(raw) != int(sizes[0]):
                return self.send_error(400)
            if issue:
                options = json.loads(raw)
                if options == {'mode': 'revoke'}:
                    inbox.revoke()
                    return self.json_response({'revoked': True})
                if options not in ({}, {'mode': 'development'}):
                    return self.send_error(400)
                self.json_response({'code': inbox.issue(development=bool(options)), 'address': self.server.base_url})
            else:
                self.json_response(inbox.receive(code, raw, peer, self.headers.get('X-Preview-Session-Support') == '1'))
        except (ValueError, RecursionError):
            self.send_error(422)
        except PermissionError:
            self.send_error(403)
        except OSError:
            self.send_error(503)

    def do_POST(self):
        """處理登入、維護、預覽與 token 輪替，不提供建構執行入口。"""
        allowed = self.server.allowed_hosts
        origin = self.headers.get('Origin')
        path = urlparse(self.path).path
        origin_ok = (
            not origin
            or urlparse(origin).netloc in allowed
            or (origin == 'null' and path == '/login')
        )
        if self.headers.get('Host') not in allowed or not origin_ok:
            self.audit_event('host_rejected', 'failure', path=path, detail='host_or_origin')
            self.send_error(403)
            return
        if path == '/login':
            self.handle_login()
            return
        if path == '/api/build-previews':
            return self.preview_request(issue=False)
        if not self.authorized():
            self.audit_event('unauthorized', 'failure', path=path)
            self.send_error(401, 'Unauthorized', '需要存取 token')
            return
        if path == '/api/build-previews/pair':
            return self.preview_request(issue=True)
        if path == '/api/maintenance':
            self.handle_maintenance()
            return
        if path != '/api/token/rotate':
            self.send_error(404)
            return
        if not self.server.lan:
            self.send_error(409, 'Conflict', 'loopback 模式不使用 token')
            return
        if not (self.server.token_managed and self.server.token):
            self.audit_event('token_rotate', 'failure', path=path, detail='unmanaged_token')
            self.send_error(409, 'Conflict', 'token 由 --token 或環境變數管理，無法從頁面重新產生')
            return
        length = int(self.headers.get('Content-Length') or 0)
        if length:
            self.rfile.read(min(length, 65536))
        try:
            token = rotate_token(self.server)
        except OSError as error:
            self.audit_event('token_rotate', 'failure', path=path, detail='write_failed')
            self.send_error(500, 'Token write failed', str(error))
            return
        self.audit_event('token_rotate', 'success', path=path, detail='rotated')
        body = json.dumps({'url': self.server.lan_url}, ensure_ascii=False).encode('utf-8')
        self.headers_for(200, 'application/json; charset=utf-8', len(body))
        self.send_header('Set-Cookie', token_cookie(token))
        self.end_headers()
        self.wfile.write(body)

    def headers_for(self, code, content_type, length):
        """送出唯讀本機服務共用安全標頭。"""
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(length))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; media-src 'self'; img-src 'self' data:; frame-ancestors 'none'")

    def json_response(self, data, status=200):
        """序列化 API 回覆，不向任務資料插入 HTML。"""
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.headers_for(status, 'application/json; charset=utf-8', len(body))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, attachment=False, cookie=None):
        """傳送已授權的檔案，支援單段 byte Range 與有界讀取。"""
        size = path.stat().st_size
        start, end, code = 0, size - 1, 200
        requested = self.headers.get('Range')
        if requested:
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', requested)
            if not match or not any(match.groups()) or size == 0:
                self.send_error(416)
                return
            a, b = match.groups()
            start = int(a) if a else max(0, size - int(b))
            end = min(size - 1, int(b)) if a and b else size - 1
            if start > end or start >= size:
                self.send_error(416)
                return
            code = 206
        content_type = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        if path.suffix == '.js':
            # 模組載入受 nosniff 約束，明確給 JavaScript MIME；不依賴系統註冊表。
            content_type = 'text/javascript; charset=utf-8'
        self.headers_for(code, content_type, max(0, end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
        if cookie:
            self.send_header('Set-Cookie', cookie)
        if code == 206:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        if attachment:
            self.send_header('Content-Disposition', 'attachment; filename="' + path.name + '"')
        self.end_headers()
        try:
            with path.open('rb') as stream:
                stream.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = stream.read(min(65536, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    """啟動唯讀服務；預設 loopback，對外綁定時要求共用 token。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18620)
    parser.add_argument('--host', default=None,
                        help='綁定位址；省略時讀 config 的 host，預設 127.0.0.1')
    parser.add_argument('--token', default=os.environ.get(TOKEN_ENV),
                        help=f'LAN 存取 token；預設讀 {TOKEN_ENV}')
    parser.add_argument('--config', default=str(CONFIG),
                        help='節點設定檔；預設 config/dashboard.toml')
    parser.add_argument('--peer', action='append', default=None,
                        help='覆寫設定檔的 SSH 管理別名，可重複')
    parser.add_argument('--no-peers', action='store_true', help='忽略設定檔節點，只顯示本機')
    args = parser.parse_args()
    if args.peer is not None and args.no_peers:
        parser.error('--peer 與 --no-peers 不能同時使用')
    try:
        peers, peer_source = resolve_peers(args.peer, args.no_peers, args.config)
    except (OSError, ValueError) as error:
        parser.error(f'無法讀取節點設定 {args.config}：{error}')
    try:
        validate_aliases(peers, source=peer_source)
    except ValueError as error:
        parser.error(str(error))
    try:
        host, host_source = resolve_host(args.host, args.config)
    except (OSError, ValueError) as error:
        parser.error(f'無法讀取 dashboard 位址設定 {args.config}：{error}')
    try:
        maintenance = load_maintenance(args.config)
    except (OSError, ValueError) as error:
        parser.error(f'無法讀取維護設定 {args.config}：{error}')
    try:
        overrides = load_maintenance_overrides()
    except (OSError, ValueError) as error:
        print(f'維護 override 無法讀取，已忽略：{error}', file=sys.stderr, flush=True)
        overrides = {}
    maintenance = merge_maintenance(maintenance, overrides)
    discover = args.peer is None and not args.no_peers
    known = set(peers) | (set(build_aliases()) if discover else set())
    ignored = sorted(set(maintenance) - known)
    if ignored:
        print(f'維護設定包含未監控節點，已忽略：{", ".join(ignored)}', file=sys.stderr, flush=True)
    maintenance = {peer: until for peer, until in maintenance.items() if peer in known or discover}
    lan = host not in LOOPBACK_HOSTS
    token_managed = False
    if lan and not args.token:
        try:
            args.token = load_or_create_token()
        except OSError as error:
            parser.error(f'無法建立 dashboard token：{error}')
        token_managed = True
        print(f'已自動產生 LAN token：{_TOKEN_FILE.relative_to(ROOT)}', flush=True)
    server = DashboardServer((host, args.port), DashboardHandler)
    server.token = args.token
    server.token_managed = token_managed
    server.lan = lan
    server.token_lock = threading.Lock()
    server.audit = AuditLog(audit_log_path(server.server_port))
    server.allowed_hosts = allowed_hosts(host, server.server_port)
    server.index = TaskIndex([ROOT / 'data/runs', openbuildnet.STATE])
    server.index.scan()
    server.index_lock = threading.Lock()
    display = display_host(host)
    server.base_url = f'http://{display}:{server.server_port}'
    server.lan_url = f'{server.base_url}/?token={args.token}' if lan else None
    server.monitor = Monitor(peers, server.server_port, display, lan, maintenance, discover=discover)
    threading.Thread(target=server.monitor.run, daemon=True).start()
    suffix = '（LAN 存取需 token）' if lan else ''
    print(f'OpenBuildNet dashboard: http://{display}:{server.server_port}{suffix}', flush=True)
    print(f'綁定：{host}（{host_source}）', flush=True)
    print(f'節點：{", ".join(server.monitor.peers) or "未設定"}（{peer_source}）', flush=True)
    if lan:
        print(f'LAN 首次開啟：{server.lan_url}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.monitor.stop.set()
        server.server_close()


if __name__ == '__main__':
    main()
