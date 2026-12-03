"""本機唯讀 dashboard：任務索引、產物串流與本機／SSH worker 診斷。"""
import argparse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time
from typing import Any, TypedDict
from urllib.parse import urlparse

import psutil
import openbuildnet
from openbuildnet_peer import RECEIVE_COMMAND
from dashboard_data import TaskIndex
from version_info import WorkerVersion, read_version

ROOT = Path(__file__).resolve().parents[1]

SAMPLE_SECONDS = 15
"""worker 診斷的取樣週期；前端依 next_check_at 顯示下次取樣時間。"""

SSH_TIMEOUT_SECONDS = 12
"""單次 worker 診斷的等待上限；逾時視為本次取樣失敗。"""


class PeerStatus(TypedDict):
    """單一 worker 的取樣狀態，直接序列化為 /api/status 的 peers 內容。

    時間欄位皆為 UTC ISO 8601。失敗時保留 data 與 last_success，
    讓畫面能同時呈現最後有效讀值與失敗持續時間。
    """

    state: str
    """pending（尚未取樣）、online（最近一次成功）或 unknown（最近一次失敗）。"""

    checking: bool
    """是否正在取樣；慢查詢期間前端顯示取樣中，不當成失敗。"""

    checked_at: str | None
    """本次取樣開始時間；失敗時仍會更新，代表最後嘗試時間。"""

    next_check_at: str | None
    """下次排定取樣時間，等於 checked_at 加 SAMPLE_SECONDS。"""

    last_success: str | None
    """最後一次成功取樣時間；失敗時不變。"""

    failures: int
    """連續失敗次數；成功後歸零，用來區分瞬斷與持續失聯。"""

    error: str | None
    """最近一次取樣失敗原因；成功後清除。"""

    data: dict[str, Any] | None
    """worker 診斷回覆原文；失敗時保留最後有效內容。"""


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


def peer_diagnostics(peer):
    """向既有 SSH 別名查詢 worker 診斷，回傳已驗證的 JSON 物件。

    Args:
        peer: 已設定的 SSH 管理別名。

    Returns:
        接收端 diagnostics 回覆。

    Raises:
        ValueError: 回覆不是含 admission 的 JSON 物件。
        OSError, subprocess.SubprocessError: SSH 無法連線或查詢逾時。"""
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


class Monitor:
    """背景取樣本機與明確設定的 SSH 節點，失聯時保留最後有效資料。"""

    def __init__(self, peers, port=None):
        """建立快照容器；取樣與磁碟版本檢查由 run() 的單一背景執行緒推進。"""
        self.peers = peers
        self.lock = threading.Lock()
        started = read_version(ROOT / 'scripts')
        self.snapshot: StatusSnapshot = {
            'server': {'pid': os.getpid(),
                       'started_at': datetime.now(timezone.utc).isoformat(),
                       'port': port or 0,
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
                             'error': None, 'data': None} for peer in peers},
        }
        self.stop = threading.Event()
        self.attempted: dict[str, float | None] = {peer: None for peer in peers}  # 上次取樣起點
        self.version_checked = time.monotonic()

    def run(self):
        """以單一背景執行緒取樣，不讓 HTTP 請求啟動 SSH 或堆積查詢。"""
        psutil.cpu_percent()
        last = time.monotonic()
        while not self.stop.wait(1):
            if time.monotonic() - self.version_checked > 30:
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
            for peer in self.peers:
                started = self.attempted[peer]
                if started is not None and time.monotonic() - started < SAMPLE_SECONDS:
                    continue
                self.check_peer(peer)

    def check_peer(self, peer):
        """執行一次 worker 診斷，並記錄排程、連續失敗次數與最後有效時間。

        取樣開始前先寫入 checking 與 next_check_at，慢查詢期間仍可從
        GET /api/status 看到取樣中，而不是被當成失敗。

        Args:
            peer: 已設定的 SSH 管理別名。"""
        started = time.monotonic()
        checked = datetime.now(timezone.utc)
        with self.lock:
            self.attempted[peer] = started
            state = self.snapshot['peers'][peer]
            state.update(checking=True, checked_at=checked.isoformat(),
                         next_check_at=(checked + timedelta(seconds=SAMPLE_SECONDS)).isoformat())
        try:
            data = peer_diagnostics(peer)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            with self.lock:
                state.update(state='unknown', checking=False,
                             error=type(error).__name__ + ': 無法取得本次 SSH 診斷',
                             failures=state['failures'] + 1)
        else:
            with self.lock:
                state.update(state='online', checking=False, data=data, error=None, failures=0,
                             last_success=datetime.now(timezone.utc).isoformat())

    def read(self) -> StatusSnapshot:
        """回傳快照；時間欄位讓前端標示資料是否過期與下次取樣。"""
        with self.lock:
            return json.loads(json.dumps(self.snapshot))


class DashboardHandler(BaseHTTPRequestHandler):
    """只服務白名單 API／靜態資產，限定 loopback Host 並支援影片 Range。"""

    def log_message(self, *_):
        pass

    def do_GET(self):
        """讀取任務／診斷或串流產物；拒絕任意路徑與第三方 Origin。"""
        allowed_hosts = {f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'}
        origin = self.headers.get('Origin')
        if self.headers.get('Host') not in allowed_hosts or (origin and urlparse(origin).netloc not in allowed_hosts):
            self.send_error(403)
            return
        path = urlparse(self.path).path
        try:
            if path == '/api/tasks':
                with self.server.index_lock:
                    result = self.server.index.scan()
                self.json_response(result)
            elif path == '/api/status':
                self.json_response(self.server.monitor.read())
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
            elif path in ('/', '/app.js', '/style.css'):
                self.send_file(ROOT / 'web' / ('index.html' if path == '/' else path[1:]))
            else:
                self.send_error(404)
        except (OSError, ValueError):
            self.send_error(404, 'File unavailable')

    def headers_for(self, code, content_type, length):
        """送出唯讀本機服務共用安全標頭。"""
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(length))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; media-src 'self'; img-src 'self' data:; frame-ancestors 'none'")

    def json_response(self, data):
        """序列化 API 回覆，不向任務資料插入 HTML。"""
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.headers_for(200, 'application/json; charset=utf-8', len(body))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, attachment=False):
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
        self.headers_for(code, content_type, max(0, end - start + 1))
        self.send_header('Accept-Ranges', 'bytes')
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
    """啟動僅綁定 127.0.0.1 的唯讀服務；連線埠占用時明確失敗。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18620)
    parser.add_argument('--peer', action='append', default=[], help='既有 SSH 管理別名，可重複')
    args = parser.parse_args()
    if any(not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.@-]*', peer) for peer in args.peer):
        parser.error('invalid SSH alias')
    server = ThreadingHTTPServer(('127.0.0.1', args.port), DashboardHandler)
    server.index = TaskIndex([ROOT / 'data/runs', openbuildnet.STATE])
    server.index.scan()
    server.index_lock = threading.Lock()
    server.monitor = Monitor(args.peer, server.server_port)
    threading.Thread(target=server.monitor.run, daemon=True).start()
    print(f'OpenBuildNet dashboard: http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.monitor.stop.set()
        server.server_close()


if __name__ == '__main__':
    main()
