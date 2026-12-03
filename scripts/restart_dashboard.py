"""停止並重新啟動本機 dashboard；只處理命令列指向 scripts/dashboard.py 的實例。"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time

import psutil

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (ROOT / 'scripts' / 'dashboard.py').resolve()


def listener_pids(port):
    """回傳監聽指定連接埠的 process ID。"""
    try:
        connections = psutil.net_connections(kind='inet')
    except psutil.Error as error:
        raise SystemExit(f'無法讀取連線資訊：{error}') from error
    return {connection.pid for connection in connections
            if connection.pid and connection.status == psutil.CONN_LISTEN
            and connection.laddr and connection.laddr.port == port}


def is_dashboard(cmdline):
    """確認命令列指向本專案的 scripts/dashboard.py。"""
    return any(part.replace('\\', '/').endswith('scripts/dashboard.py')
               for part in cmdline)


def parse_options(cmdline):
    """從既有 process 的命令列取出 --host、--token 與 --peer。"""
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--host')
    parser.add_argument('--token')
    parser.add_argument('--peer', action='append', default=[])
    known, _ = parser.parse_known_args(cmdline)
    return known


def stop(pid):
    """終止 process；五秒內未結束才強制停止。"""
    process = psutil.Process(pid)
    process.terminate()
    try:
        process.wait(5)
    except psutil.TimeoutExpired:
        process.kill()
        process.wait(5)


def start_arguments(port, host, peers):
    """組出新 process 的 python 參數；token 只走環境變數。"""
    arguments = [sys.executable, '-B', str(SCRIPT), '--port', str(port)]
    if host:
        arguments.extend(['--host', host])
    for peer in peers or []:
        arguments.extend(['--peer', peer])
    return arguments


def restart(port, host=None, peers=None, token=None):
    """停止既有 dashboard，回傳新 process 的啟動設定。

    Why: 重啟後由呼叫端在同一個終端前景啟動 dashboard，Ctrl+C 與輸出
    都能直接操作；不建立沒有 terminal 的分離 process。

    Args:
        port: 監聽與重啟的連接埠。
        host: 覆寫綁定位址；省略時沿用既有 process 的參數。
        peers: 覆寫 SSH 別名；省略時沿用既有 process 的參數。
        token: 覆寫 LAN token；省略時沿用既有參數或環境變數。

    Returns:
        {'host': ..., 'peers': [...], 'token': ...} 供 exec 使用。

    Raises:
        SystemExit: 連接埠由其他程式占用，或停止後仍未釋放。"""
    pids = listener_pids(port)
    inherited = None
    for pid in pids:
        try:
            cmdline = psutil.Process(pid).cmdline()
        except psutil.Error as error:
            raise SystemExit(f'無法讀取 PID {pid} 的命令列：{error}') from error
        if not is_dashboard(cmdline):
            raise SystemExit(f'連接埠 {port} 由其他程式占用：PID {pid} {cmdline}')
        inherited = inherited or parse_options(cmdline[1:])
    if inherited is not None:
        host = host or inherited.host
        peers = peers or inherited.peer
        token = token or inherited.token
    for pid in pids:
        stop(pid)
    deadline = time.monotonic() + 5
    while listener_pids(port):
        if time.monotonic() > deadline:
            raise SystemExit(f'連接埠 {port} 在停止後仍被占用。')
        time.sleep(0.1)
    return {'host': host or '127.0.0.1', 'peers': peers or [], 'token': token}


def display_host(bind_host):
    """回傳畫面上可點擊的位址；0.0.0.0 時使用預設路由 IP。"""
    if bind_host not in ('0.0.0.0', '::'):
        return bind_host
    try:
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 80))
            return probe.getsockname()[0]
    except OSError:
        return '127.0.0.1'


def main():
    """CLI：停止舊 dashboard，並在同一終端前景啟動新 process。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18620)
    parser.add_argument('--host')
    parser.add_argument('--peer', action='append')
    parser.add_argument('--token', default=os.environ.get('OPENBUILDNET_DASHBOARD_TOKEN'))
    args = parser.parse_args()
    config = restart(args.port, args.host, args.peer, args.token)
    environment = os.environ.copy()
    if config['token']:
        environment['OPENBUILDNET_DASHBOARD_TOKEN'] = config['token']
    print(f'重新啟動 dashboard：http://{display_host(config["host"])}:{args.port}', flush=True)
    process = subprocess.Popen(start_arguments(args.port, config['host'], config['peers']),
                               cwd=str(ROOT), env=environment)
    try:
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        return process.wait()


if __name__ == '__main__':
    sys.exit(main())
