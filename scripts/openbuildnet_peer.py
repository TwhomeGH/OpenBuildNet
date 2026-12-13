"""透過手動設定的 SSH 節點交換建構任務、診斷與授權請求。"""
import argparse
import base64
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, TypedDict
import uuid

import nodes_config
import openbuildnet
import worker_history
from version_info import WorkerVersion, read_version
from worker_events import LinuxResourceEvents

MAX_REQUEST = 1024 * 1024
MAX_LOG = 1024 * 1024
MIB = 1024 * 1024
MONITOR_DEFAULTS = {"active_seconds": 10, "pressure_seconds": 2, "full_seconds": 900,
                    "event_seconds": 1, "recovery_seconds": 30, "recovery_margin_bytes": 64 * MIB}
DEFAULT_RESERVES = {"memory": 256 * MIB, "persistent_disk": 1024 * MIB,
                    "snapshot_disk": 64 * MIB}
RECEIVE_COMMAND = (
    'if [ -x "$HOME/.local/bin/openbuildnet-peer" ]; then '
    'exec "$HOME/.local/bin/openbuildnet-peer" receive; '
    'else exec openbuildnet-peer receive; fi'
)


def _measurement(scope, source, reader):
    """讀取可用 byte 數；量測失敗時回報 unknown，供接單判定保守處理。"""
    try:
        available = reader()
    except (OSError, ValueError, StopIteration, subprocess.SubprocessError):
        return {"scope": scope, "source": source, "measurement_status": "unknown",
                "measured_at": None, "available_bytes": None}
    return {"scope": scope, "source": source, "measurement_status": "ok",
            "measured_at": datetime.now(timezone.utc).isoformat(), "available_bytes": available}


def _disk_measurement(path):
    """讀取磁碟可用量與裝置 ID，用來辨識共用容量的路徑。"""
    reading = _measurement(None, str(path), lambda: shutil.disk_usage(path).free)
    try:
        reading["scope"] = f"filesystem:{path.stat().st_dev}"
    except OSError:
        pass
    return reading


def _available_memory():
    """由 MemAvailable 讀取 Linux 可用 RAM，缺少欄位時回報量測失敗。"""
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise ValueError("MemAvailable is missing")


def _measure_resources():
    """量測 Linux 主機與本機 Docker 的資源，提供唯讀診斷及接單檢查。"""
    if sys.platform != "linux":
        return None
    resources = {
        "memory": _measurement("linux-host", "/proc/meminfo:MemAvailable", _available_memory),
        "state_disk": _disk_measurement(openbuildnet.STATE),
        "snapshot_disk": _disk_measurement(Path(tempfile.gettempdir())),
    }
    try:
        endpoint = os.environ.get("DOCKER_HOST") if not os.environ.get("DOCKER_CONTEXT") else None
        if not endpoint:
            endpoint = openbuildnet.docker(
                "context", "inspect", "--format", "{{.Endpoints.docker.Host}}",
                capture_output=True, text=True, timeout=5,
            ).stdout.strip()
        if endpoint not in ("unix:///var/run/docker.sock", "unix:///run/docker.sock"):
            raise ValueError("expected the local system Docker socket")
        info = json.loads(openbuildnet.docker(
            "info", "--format", "{{json .}}", capture_output=True, text=True, timeout=5,
        ).stdout)
        root = Path(info["DockerRootDir"])
        if not root.is_absolute():
            raise ValueError("missing Docker storage directory")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        resources["runtime_disk"] = {
            "scope": None, "source": "DockerRootDir", "measurement_status": "unknown",
            "measured_at": None, "available_bytes": None,
        }
        return resources

    resources["runtime_disk"] = _disk_measurement(root)
    if ["driver-type", "io.containerd.snapshotter.v1"] in (info.get("DriverStatus") or []):
        containerd_root = Path(os.environ.get("OPENBUILDNET_CONTAINERD_ROOT", "/var/lib/containerd"))
        resources["containerd_disk"] = _disk_measurement(containerd_root)
    return resources


def _system_reserves():
    """讀取接收端環境變數中的系統保留量，拒絕負數設定。"""
    reserves = {}
    for resource, default in DEFAULT_RESERVES.items():
        value = int(os.environ.get(f"OPENBUILDNET_{resource.upper()}_RESERVE_BYTES", default))
        if value < 0:
            raise ValueError(f"{resource} reserve cannot be negative")
        reserves[resource] = value
    return reserves


def _monitor_settings():
    """讀取監看排程設定，驗證數值有限且量測間隔為正數。"""
    settings = {}
    for name, default in MONITOR_DEFAULTS.items():
        raw = os.environ.get(f"OPENBUILDNET_MONITOR_{name.upper()}", default)
        value = int(raw) if name.endswith("_bytes") else float(raw)
        if not 0 <= value < float("inf"):
            raise ValueError(f"invalid monitor setting: {name}")
        if name.endswith("_seconds") and name != "recovery_seconds" and value == 0:
            raise ValueError(f"monitor interval must be positive: {name}")
        settings[name] = value
    settings["events_enabled"] = os.environ.get("OPENBUILDNET_MONITOR_EVENTS", "1") != "0"
    return settings


def _refresh_resources(previous):
    """沿用已辨識的 Linux 儲存路徑更新容量，降低反覆查詢 Docker 的成本。"""
    readings = {"memory": _measurement("linux-host", "/proc/meminfo:MemAvailable", _available_memory)}
    for resource, reading in previous.items():
        if resource != "memory":
            readings[resource] = _disk_measurement(Path(reading["source"]))
    return readings


def _resource_pools(resources, reserves):
    """以實體容量池彙整讀值、系統保留與每筆任務的估算。"""
    pools = {}
    for resource, reading in resources.items():
        scope = reading["scope"]
        if reading["measurement_status"] != "ok" or scope is None:
            return {}, resource
        if resource == "memory":
            pools[scope] = {"available": reading["available_bytes"], "reserve": reserves["memory"],
                            "demands": {"memory": 128 * MIB}, "resources": [resource]}
            continue
        pool = pools.setdefault(scope, {"available": reading["available_bytes"], "reserve": 0,
                                        "demands": {}, "resources": []})
        pool["available"] = min(pool["available"], reading["available_bytes"])
        pool["resources"].append(resource)
        if resource == "snapshot_disk":
            policy, demand, purpose = "snapshot_disk", 16 * MIB, "snapshot"
        elif resource == "state_disk":
            policy, demand, purpose = "persistent_disk", 16 * MIB, "state"
        else:
            # Docker 與 containerd 可能共用同一容量池，因此儲存需求只保留一次。
            policy, demand, purpose = "persistent_disk", 128 * MIB, "runtime"
        pool["reserve"] = max(pool["reserve"], reserves[policy])
        pool["demands"][purpose] = demand
    return pools, None


def _resource_rejection(resources, reserves, *, include_task=True):
    """以診斷使用的相同容量池判定保留線及新任務需求。"""
    pools, missing = _resource_pools(resources, reserves)
    if missing:
        return {"accepted": False, "reason": "resource_unavailable", "resource": missing}

    for scope, pool in pools.items():
        demand = sum(pool["demands"].values()) if include_task else 0
        if pool["available"] < pool["reserve"] + demand:
            if "memory" in pool["resources"]:
                return {"accepted": False, "reason": "insufficient_memory", "resource": "memory"}
            return {"accepted": False, "reason": "insufficient_disk",
                    "scope": scope, "resources": pool["resources"]}
    return None


def _capacity_budget(resources, reserves, occupied=False):
    """以檔案系統為配額單位，核算歷史任務資料與單一名額的保守承諾量。"""
    if resources is None:
        return None, None
    pools, missing = _resource_pools(resources, reserves)
    if missing:
        return None, {"accepted": False, "reason": "resource_unavailable", "resource": missing}
    report = {}
    rejection = None
    try:
        retained = 0
        active_id = None
        if occupied:
            try:
                active_id = json.loads((openbuildnet.STATE / "peer-active.json").read_text())["task_id"]
            except FileNotFoundError:
                pass
        for directory in openbuildnet.STATE.iterdir():
            if directory.name == active_id or not re.fullmatch("[0-9a-f]{32}", directory.name):
                continue
            if directory.is_symlink() or not directory.is_dir():
                continue
            for folder in (directory, directory / "artifacts"):
                if folder.is_symlink() or not folder.is_dir():
                    continue
                retained += sum(p.stat().st_size for p in folder.iterdir()
                                if not p.is_symlink() and p.is_file())
        for scope, pool in pools.items():
            memory = "memory" in pool["resources"]
            key = "OPENBUILDNET_" + ("MEMORY" if memory else "DISK") + "_WORKER_LIMIT_BYTES"
            raw = os.environ.get(key)
            limit = int(raw) if raw is not None else None
            if limit is not None and limit < 0:
                raise ValueError(key)
            estimate = sum(pool["demands"].values())
            reserved = estimate if occupied else 0
            history = retained if "state_disk" in pool["resources"] else 0
            headroom = max(0, pool["available"] - pool["reserve"])
            effective = max(0, headroom - reserved)
            if limit is not None:
                remaining = max(0, limit - history - reserved)
                effective = min(effective, remaining)
                if remaining < estimate and rejection is None:
                    rejection = {"accepted": False, "reason": "worker_quota_exceeded", "scope": scope}
            report[scope] = dict(resources=pool["resources"], available_bytes=pool["available"],
                                 system_reserve_bytes=pool["reserve"], task_estimate_bytes=estimate,
                                 headroom_bytes=headroom, worker_limit_bytes=limit,
                                 reserved_bytes=reserved, retained_bytes=history,
                                 conservative_reservation=occupied, effective_available_bytes=effective)
    except (OSError, ValueError, KeyError):
        return None, {"accepted": False, "reason": "resource_unavailable", "resource": "worker_budget"}
    return report, rejection


def _runtime_info():
    """收集本次 process 與主機資訊，區分主機原生與容器執行。"""
    return {'pid': os.getpid(), 'python': sys.version.split()[0],
            'executable': sys.executable, 'hostname': socket.gethostname(),
            'machine': platform.machine(), 'cwd': os.getcwd(),
            'containerized': Path('/.dockerenv').exists()}


def _monitor_service():
    """查詢 systemd 使用者服務的 PID 與啟動時間；不可用時回報 unknown。"""
    try:
        result = subprocess.run(
            ['systemctl', '--user', 'show', 'openbuildnet-monitor.service',
             '--timestamp=unix', '-p', 'ActiveState', '-p', 'MainPID',
             '-p', 'ActiveEnterTimestamp'],
            capture_output=True, text=True, timeout=5, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return {'state': 'unknown', 'pid': None, 'since': None}
    values = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    pid = values.get('MainPID', '0')
    since = values.get('ActiveEnterTimestamp') or None
    if since and since.startswith('@') and since[1:].isdigit():
        since = datetime.fromtimestamp(int(since[1:]), timezone.utc).isoformat()
    return {'state': values.get('ActiveState') or 'unknown',
            'pid': int(pid) if pid.isdigit() and int(pid) > 0 else None,
            'since': since}


def _write_json(path, value):
    """以原子替換發布完整 JSON 快照，避免並行查詢讀到半份內容。"""
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value), encoding="utf-8")
    for attempt in range(5):
        try:
            pending.replace(path)
            return
        except PermissionError:
            # Windows 正在讀取快照時可能暫時禁止替換，短暫重試可避開讀寫競爭。
            if attempt == 4:
                raise
            time.sleep(0.01)


def _resource_health(resources, reserves, *, warning_margin_bytes=0):
    """回報系統保留線的健康狀態，另由接單流程檢查新任務需求。"""
    rejection = _resource_rejection(resources, reserves, include_task=False)
    health = {"measured_at": datetime.now(timezone.utc).isoformat(), "status": "healthy"}
    if rejection:
        health.update({key: value for key, value in rejection.items() if key != "accepted"})
        health["status"] = "pressure"
        if rejection["reason"] == "resource_unavailable":
            health["status"] = "unknown"
    elif warning_margin_bytes:
        warning_reserves = {key: value + warning_margin_bytes for key, value in reserves.items()}
        warning = _resource_rejection(resources, warning_reserves, include_task=False)
        if warning:
            health.update({key: value for key, value in warning.items() if key != "accepted"})
            health.update(status="warning", reason="approaching_reserve")
    return health


def _admission_gate(resources, reserves, settings):
    """保存停接與恢復判定，讓 SSH 請求及監看服務共用觀察狀態。"""
    pressure = _resource_rejection(resources, reserves, include_task=False)
    recovery_reserves = {
        key: value + settings["recovery_margin_bytes"] for key, value in reserves.items()
    }
    enough_to_recover = _resource_rejection(resources, recovery_reserves, include_task=False) is None
    now = time.time()
    with closing(sqlite3.connect(openbuildnet.STATE / "peer-health.sqlite3", timeout=2)) as database:
        database.execute("CREATE TABLE IF NOT EXISTS health (id INTEGER PRIMARY KEY, payload TEXT)")
        database.execute("BEGIN IMMEDIATE")
        row = database.execute("SELECT payload FROM health WHERE id = 1").fetchone()
        gate = json.loads(row[0]) if row else {"paused": False, "recovery_since": None}
        if pressure:
            gate.update(paused=True, recovery_since=None, reason=pressure["reason"])
        elif gate["paused"]:
            gate["reason"] = "recovering_resources"
            if not enough_to_recover:
                gate["recovery_since"] = None
            else:
                if gate["recovery_since"] is None or gate["recovery_since"] > now:
                    gate["recovery_since"] = now
                if now - gate["recovery_since"] >= settings["recovery_seconds"]:
                    gate.update(paused=False, recovery_since=None, reason=None)
        else:
            gate["reason"] = None
        gate["checked_at"] = datetime.now(timezone.utc).isoformat()
        database.execute("INSERT OR REPLACE INTO health VALUES (1, ?)", (json.dumps(gate),))
        database.commit()
    return gate


def _watch_task_memory(events, task_id):
    """找出本機容器的 cgroup 並訂閱 memory.events，供超限與 OOM 診斷使用。"""
    if events.memory_path is not None:
        return
    try:
        inspection = openbuildnet.docker(
            "inspect", "--format", "{{.State.Pid}}", f"openbuildnet-{task_id}",
            capture_output=True, text=True, timeout=2,
        )
        pid = int(inspection.stdout)
        if pid <= 0:
            return
        for line in Path(f"/proc/{pid}/cgroup").read_text(encoding="ascii").splitlines():
            if line.startswith("0::"):
                relative = line[3:].lstrip("/")
                path = (Path("/sys/fs/cgroup") / relative / "memory.events").resolve()
                if not path.is_relative_to(Path("/sys/fs/cgroup")):
                    raise ValueError("unexpected cgroup path")
                events.watch_memory(path)
                return
        events.errors["memory_events"] = "cgroup v2 path unavailable"
    except (FileNotFoundError, subprocess.CalledProcessError):
        # 監看涵蓋容器建立前與清理後，這兩個階段允許查不到容器。
        pass
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        events.errors["memory_events"] = str(error)


@contextmanager
def _monitor_resources(active_path, active, resources, reserves, *, idle=False) -> Iterator[dict[str, Any] | None]:
    """在 Linux 任務期間或空閒服務中監看資源，產生可保存的報告。

        Args:
            active_path: 供其他請求讀取的原子快照路徑。
            active: 任務身分與開始時間，或常駐服務的識別。
            resources: 初次接單的量測結果；不支援的平台使用 None。
            reserves: 接收端設定的系統保留量。
            idle: 是否採用空閒監看服務的完整核對間隔。

        Yields:
            最新讀值、事件與去重後的健康狀態轉換；不支援時為 None。"""
    if resources is None:
        yield None
        return

    settings = _monitor_settings()
    report = {"settings": settings, "events": []}
    stopped = threading.Event()
    wake_source = []

    def record(readings, subscriptions, trigger):
        """更新健康轉換、接單觀察期與事件計數，發布可供查詢的快照。"""
        health = _resource_health(
            readings, reserves, warning_margin_bytes=settings["recovery_margin_bytes"]
        )
        identity = {key: value for key, value in health.items() if key != "measured_at"}
        previous = report["events"][-1] if report["events"] else {}
        if identity != {key: value for key, value in previous.items() if key != "measured_at"}:
            report["events"].append(health)
            if len(report["events"]) > 128:
                report["events"].pop(0)
                report["events_dropped"] = report.get("events_dropped", 0) + 1
        report["latest"] = health
        report["admission_gate"] = _admission_gate(readings, reserves, settings)
        report["mode"] = "polling_fallback" if subscriptions.errors else "events_with_polling"
        report["subscription_errors"] = dict(subscriptions.errors)
        report["event_counts"] = dict(subscriptions.counts)
        report["event_sources"] = [
            name for name in subscriptions.sources.values() if name != "wakeup"
        ]
        report["last_trigger"] = trigger
        try:
            _write_json(active_path, {**active, "resource_monitor": report})
        except OSError as error:
            # 讀取端暫時鎖住快照檔時不終止監看，下一輪再嘗試發布。
            report["publish_error"] = str(error)
        else:
            report.pop("publish_error", None)

    def sample():
        """依事件、容量檢查及完整核對期限排程，結束時釋放訂閱。"""
        subscriptions = None
        try:
            subscriptions = LinuxResourceEvents(settings["events_enabled"])
            wake_source[:] = [subscriptions]
            readings = resources
            report["last_subscription_check"] = datetime.now(timezone.utc).isoformat()
            record(readings, subscriptions, "startup")
            now = time.monotonic()
            last_sample, last_full, last_attach = now, now, now - 1
            pending_events = False
            while not stopped.is_set():
                now = time.monotonic()
                if settings["events_enabled"] and active.get("task_id") and now - last_attach >= 1:
                    _watch_task_memory(subscriptions, active["task_id"])
                    last_attach = now
                full_due = now - last_full >= settings["full_seconds"]
                pressured = report["latest"]["status"] != "healthy" or report["admission_gate"]["paused"]
                interval = settings["active_seconds"]
                if idle and not subscriptions.errors:
                    interval = settings["full_seconds"]
                if pressured:
                    interval = settings["pressure_seconds"]
                event_due = pending_events and now - last_sample >= settings["event_seconds"]
                if full_due or event_due or now - last_sample >= interval:
                    if full_due:
                        counts = dict(subscriptions.counts)
                        memory_path = subscriptions.memory_path
                        memory_counts = dict(subscriptions.memory_counts)
                        subscriptions.close()
                        subscriptions = LinuxResourceEvents(settings["events_enabled"])
                        wake_source[:] = [subscriptions]
                        subscriptions.counts.update(counts)
                        if memory_path is not None and memory_path.is_file():
                            subscriptions.watch_memory(memory_path, memory_counts)
                        readings = _measure_resources()
                        report["last_subscription_check"] = datetime.now(timezone.utc).isoformat()
                        last_full = time.monotonic()
                        trigger = "full_check"
                    else:
                        readings = _refresh_resources(readings)
                        trigger = "event" if event_due else "capacity_check"
                    record(readings, subscriptions, trigger)
                    last_sample = time.monotonic()
                    pending_events = False
                    if report["latest"]["status"] != "healthy" or report["admission_gate"]["paused"]:
                        interval = settings["pressure_seconds"]
                deadline = min(last_full + settings["full_seconds"], last_sample + interval)
                if pending_events:
                    deadline = min(deadline, last_sample + settings["event_seconds"])
                if settings["events_enabled"] and active.get("task_id") and subscriptions.memory_path is None:
                    deadline = min(deadline, last_attach + 1)
                pending_events = bool(subscriptions.wait(max(0, deadline - time.monotonic()))) or pending_events
            record(_refresh_resources(readings), subscriptions, "shutdown")
        except (OSError, ValueError, TypeError, KeyError, AttributeError,
                sqlite3.Error, subprocess.SubprocessError) as error:
            # 診斷發布失敗仍需保留建構結果，將監看失敗另外記錄。
            report["error"] = str(error)
            report["latest"] = {
                "measured_at": datetime.now(timezone.utc).isoformat(),
                "status": "unknown", "reason": "monitor_failed",
            }
            report["events"].append(report["latest"])
            try:
                _write_json(active_path, {**active, "resource_monitor": report})
            except OSError:
                pass
        finally:
            if subscriptions is not None:
                subscriptions.close()

    monitor = threading.Thread(target=sample, name="worker-resource-monitor", daemon=True)
    monitor.start()
    try:
        yield report
    finally:
        stopped.set()
        if wake_source:
            wake_source[0].wake()
        monitor.join()


# diagnostics 回覆的欄位契約由 _receive 組出；測試會比對實際鍵集合，
# 新增欄位時必須同步更新這些 TypedDict，否則生成文件與實際回覆會不一致。
class WorkspacePolicy(TypedDict):
    """容器內建構工作區的掛載與大小限制。"""

    path: str
    """工作區掛載路徑。"""

    backend: str
    """儲存後端；tmpfs 表示只存在記憶體且受大小限制。"""

    limit_bytes: int
    """工作區大小上限（byte）。"""

    read_only_root: bool
    """根檔案系統是否唯讀。"""


class Admission(TypedDict):
    """是否接受新任務及拒絕原因。"""

    accepting: bool
    """名額、資源保留線與清理狀態都通過才為 True。"""

    reason: str | None
    """拒絕原因；可接單時為 None。"""


class ActiveTask(TypedDict, total=False):
    """接收端保留的活動任務；沒有活動任務時為 None。

    task_id、status 與 started_at 一定存在；cleanup_error 只在清理失敗時出現。
    """

    task_id: str
    """32 位十六進位任務 ID；容器名稱固定為 openbuildnet-<task_id>。"""

    status: str
    """running 或 cleanup_pending。"""

    started_at: str
    """任務開始時間（UTC ISO 8601）。"""

    cleanup_error: str
    """清理失敗原因；cleanup_pending 時用來核對殘留容器。"""


class RuntimeInfo(TypedDict):
    """本次診斷請求的執行環境；接收端是每次 SSH 連線的短命 process。"""

    pid: int
    """本次請求的 process ID；不是長駐服務。"""

    python: str
    """執行接收端的 Python 版本。"""

    executable: str
    """實際使用的 Python 執行檔。"""

    hostname: str
    """主機名稱。"""

    machine: str
    """CPU 架構，例如 x86_64。"""

    cwd: str
    """接收端的工作目錄。"""

    containerized: bool
    """是否在容器內執行；主機原生診斷為 False。"""


class MonitorService(TypedDict):
    """資源監看使用者服務狀態；systemctl 不可用時 state 為 unknown。"""

    state: str
    """active、inactive、failed 或 unknown。"""

    pid: int | None
    """服務主 process；沒有或不可用時為 None。"""

    since: str | None
    """服務進入目前狀態的時間；不可用時為 None。"""


class DiagnosticsReply(TypedDict):
    """diagnostics 操作的完整回覆，由 _receive 在接單鎖內組出。

    `resources`、`resource_pools` 等量測欄位在非 Linux 或量測失敗時為 None；
    `worker_monitor` 在監看服務尚未寫入報告時為 None。
    """

    platform: str
    """worker 的 Docker 映像平台，例如 linux/amd64。"""

    image: str
    """worker 使用的建構映像標籤。"""

    available: int
    """目前可用執行名額（0 或 1）。"""

    workspace_policy: WorkspacePolicy
    """建構工作區的掛載與大小限制。"""

    resources: dict[str, dict[str, Any]] | None
    """各容量來源的實測讀值，以 memory、state_disk 等鍵區分。"""

    resource_pools: dict[str, dict[str, Any]] | None
    """以容量池彙整的保留量、配額與有效可派工容量。"""

    resource_health: dict[str, Any] | None
    """系統保留線健康狀態；pressure 或 warning 時附帶原因。"""

    admission: Admission
    """接單判定與原因。"""

    admission_gate: dict[str, Any] | None
    """停接與恢復觀察狀態；非 Linux 時為 None。"""

    worker_monitor: dict[str, Any] | None
    """worker 資源監看服務的最後報告；尚未寫入時為 None。"""

    active_task: ActiveTask | None
    """目前保留的任務；沒有時為 None。"""

    worker_version: WorkerVersion
    """接收端程式版本；部署時讀 version.json，開發目錄則由 git 推導。"""

    protocol_version: int | None
    """worker 協定版本；舊版未回報時為 None。"""

    features: list[str]
    """此版本支援的操作與行為。"""

    runtime: RuntimeInfo
    """本次診斷 process 的執行環境，用來區分主機原生與容器。"""

    monitor_service: MonitorService
    """資源監看使用者服務狀態；接收端本身沒有長駐 PID。"""


def _receive(request, *, before_accept=None):
    """依接收端容量政策處理一筆請求。

        Args:
            request: 已準備好的建構或診斷操作。
            before_accept: 在容量鎖內呼叫的可信函式，可更新操作或回傳拒絕。

        Returns:
            診斷資料、接受結果或拒絕原因。"""
    operation = request["operation"]
    if operation not in ("capabilities", "diagnostics", "history", "submit"):
        raise ValueError("unknown operation")
    if operation == "history":
        if before_accept is not None:
            rejection = before_accept()
            if rejection:
                return rejection
        limit = request.get("limit", 20)
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("history limit must be an integer from 1 to 200")
        openbuildnet.STATE.mkdir(parents=True, exist_ok=True)
        response = worker_history.summary(openbuildnet.STATE, limit)
        active_path = openbuildnet.STATE / "peer-active.json"
        try:
            response["active_task"] = json.loads(active_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            response["active_task"] = None
        return response

    platform = openbuildnet.docker(
        "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}",
        openbuildnet.IMAGE, capture_output=True, text=True, timeout=15,
    ).stdout.strip()
    openbuildnet.STATE.mkdir(parents=True, exist_ok=True)
    active_path = openbuildnet.STATE / "peer-active.json"
    with closing(sqlite3.connect(openbuildnet.STATE / "peer.sqlite3", timeout=0)) as capacity:
        try:
            capacity.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            if str(error) != "database is locked":
                raise
            available = 0
        else:
            available = 1
        if before_accept is not None:
            rejection = before_accept()
            if rejection:
                return rejection

        cleanup_pending = False
        # 已取得鎖但仍有活動紀錄，表示前次清理未確認或接收程序曾中斷。
        if available and active_path.exists():
            previous = json.loads(active_path.read_text(encoding="utf-8"))
            previous_id = previous["task_id"]
            if not re.fullmatch(r"[0-9a-f]{32}", previous_id):
                raise ValueError("invalid persisted task ID")
            name = f"openbuildnet-{previous_id}"
            try:
                listing = openbuildnet.docker(
                    "ps", "--all", "--filter", f"name=^/{name}$", "--format", "{{.Names}}",
                    capture_output=True, text=True, timeout=5,
                )
                cleanup_pending = bool(listing.stdout.strip())
            except (OSError, subprocess.SubprocessError):
                cleanup_pending = True
            if cleanup_pending:
                available = 0
            else:
                active_path.unlink()

        if operation in ("capabilities", "diagnostics"):
            worker_version = read_version(Path(__file__).resolve().parent)
            response = {"platform": platform, "image": openbuildnet.IMAGE, "available": available,
                        "worker_version": worker_version,
                        "protocol_version": worker_version.get("protocol_version"),
                        "features": worker_version.get("features") or []}
            if operation == "diagnostics":
                response["runtime"] = _runtime_info()
                response["monitor_service"] = _monitor_service()
                response["workspace_policy"] = {"path": "/tmp", "backend": "tmpfs",
                                                "limit_bytes": openbuildnet.WORKSPACE_BYTES,
                                                "read_only_root": True}
                resources = _measure_resources()
                reserves = _system_reserves()
                gate = _admission_gate(resources, reserves, _monitor_settings()) if resources is not None else None
                rejection = _resource_rejection(resources, reserves) if resources is not None else None
                response["resources"] = resources
                response["resource_pools"], quota = _capacity_budget(resources, reserves, not available)
                rejection = rejection or quota
                response["resource_health"] = (
                    _resource_health(resources, reserves,
                                     warning_margin_bytes=_monitor_settings()["recovery_margin_bytes"])
                    if resources is not None else None
                )
                admission_reason = rejection["reason"] if rejection else None
                if gate and gate["paused"]:
                    admission_reason = gate["reason"]
                if not available:
                    admission_reason = "cleanup_pending" if cleanup_pending else "busy"
                response["admission"] = {
                    "accepting": bool(available) and admission_reason is None,
                    "reason": admission_reason,
                }
                response["admission_gate"] = gate
                try:
                    response["worker_monitor"] = json.loads(
                        (openbuildnet.STATE / "peer-health.json").read_text(encoding="utf-8")
                    )
                    monitor = response["worker_monitor"]["resource_monitor"]
                    measured = datetime.fromisoformat(monitor["latest"]["measured_at"])
                    age = (datetime.now(timezone.utc) - measured).total_seconds()
                    response["worker_monitor"]["stale"] = age > monitor["settings"]["full_seconds"] + 10
                except FileNotFoundError:
                    response["worker_monitor"] = None
                response["active_task"] = None
                if not available:
                    try:
                        response["active_task"] = json.loads(active_path.read_text(encoding="utf-8"))
                    except FileNotFoundError:
                        # 任務尚未啟動或正在回傳結果時，名額可能已被保留。
                        pass
            return response
        if not available:
            return {"accepted": False, "reason": "cleanup_pending" if cleanup_pending else "busy"}
        if request["platform"] != platform or request["image"] != openbuildnet.IMAGE:
            return {"accepted": False, "reason": "unsupported environment"}

        resources = _measure_resources()
        reserves = _system_reserves()
        if resources is not None:
            gate = _admission_gate(resources, reserves, _monitor_settings())
            rejection = _resource_rejection(resources, reserves)
            if rejection:
                return rejection
            if gate["paused"]:
                return {"accepted": False, "reason": gate["reason"]}
            _, quota = _capacity_budget(resources, reserves)
            if quota:
                return quota

        task_id = uuid.uuid4().hex
        active = {"task_id": task_id, "status": "running",
                  "started_at": datetime.now(timezone.utc).isoformat()}
        _write_json(active_path, active)
        with _monitor_resources(active_path, active, resources, reserves) as report:
            result = openbuildnet.run(
                request["task"], task_id=task_id,
                execution_deadline=request.get("_execution_deadline"),
            )
        if report is not None:
            result["resource_monitor"] = report
            _write_json(openbuildnet.STATE / task_id / "result.json", result)
        if "cleanup_error" in result:
            _write_json(active_path, {**active, "status": "cleanup_pending",
                                      "cleanup_error": result["cleanup_error"]})
        else:
            active_path.unlink(missing_ok=True)
        return {"accepted": True, "result": _encode_result(result)}


def _encode_result(result):
    """將持久結果中的日誌與產物編碼成回傳格式，保留原始結果的本機路徑。"""
    result = dict(result)
    artifact = Path(result["artifact"]) if result["artifact"] else None
    with Path(result["log"]).open("rb") as log:
        contents = log.read(MAX_LOG + 1)
    result["log"] = base64.b64encode(contents[:MAX_LOG]).decode("ascii")
    result["log_truncated"] = len(contents) > MAX_LOG
    result["artifact"] = (
        {"name": artifact.name, "contents": base64.b64encode(artifact.read_bytes()).decode("ascii")}
        if artifact else None
    )
    return result


def _exchange(peer, request):
    """透過已認證的 SSH 連線送出 JSON，並讀取對端的完整回覆。"""
    payload = json.dumps(request).encode("utf-8")
    if len(payload) > MAX_REQUEST:
        raise ValueError("request exceeds 1 MiB")
    reply = subprocess.run(
        ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
         "-o", "ConnectTimeout=10", "--", peer, RECEIVE_COMMAND],
        input=payload, stdout=subprocess.PIPE, check=True, timeout=420,
    )
    return json.loads(reply.stdout)


def _describe_version(version):
    """將版本資訊轉成單行描述；缺欄位時標示未知。"""
    version = version or {}
    commit = version.get('commit')
    if not commit:
        return '版本未知（後端未回報）'
    flags = [version.get('source') or 'unknown']
    if version.get('release_id'):
        flags.append(f"release {version['release_id']}")
    if version.get('protocol_version'):
        flags.append(f"協定 {version['protocol_version']}")
    if version.get('dirty'):
        flags.append('dirty')
    return f'{commit[:7]}（{" · ".join(flags)}）'


def version_status(local, remote):
    """比對本機與 worker 版本，優先比較 worker 程式內容。

    Args:
        local: 本機 scripts 的版本資訊。
        remote: worker 回報的 worker_version。

    Returns:
        (True, 一致說明) 或 (False, 需更新或無法判定的原因)。"""
    local = local or {}
    remote = remote or {}
    local_commit = local.get('commit')
    remote_commit = remote.get('commit')
    if not remote_commit:
        return False, 'worker 未回報版本，可能是尚未更新到支援版本回報的後端。'
    if not local_commit:
        return False, '本機不是 git 工作樹，無法比對版本。'
    local_protocol = local.get('protocol_version')
    remote_protocol = remote.get('protocol_version')
    if local_protocol and remote_protocol and local_protocol != remote_protocol:
        return False, f'協定不同：本機 {local_protocol}，worker {remote_protocol}。'
    local_digest = local.get('content_sha256')
    remote_digest = remote.get('content_sha256')
    if local_digest and remote_digest:
        if local_digest != remote_digest:
            return False, (
                f'worker 程式內容不同：本機 {local_digest[:12]}，worker {remote_digest[:12]}'
                f'（本機 {local_commit[:7]}，worker {remote_commit[:7]}）。')
        if remote.get('dirty'):
            return False, f'worker 版本 {remote_commit[:7]} 含未提交變更。'
        if remote_protocol is None:
            return False, 'worker 未回報協定版本，需更新到支援版本回報的後端。'
        if local_commit != remote_commit:
            message = (f'worker 程式內容一致（{local_digest[:12]}）；'
                       f'本機 commit {local_commit[:7]} 較新，差異不含 worker 程式。')
        else:
            message = f'worker 程式內容一致（{local_digest[:12]}）。'
        if local.get('dirty'):
            message += ' 本機有其他未提交變更，但不影響 worker 程式。'
        return True, message
    # 舊 worker 或舊本機版本沒有內容雜湊時，退回 release／commit 比對。
    local_release = local.get('release_id')
    remote_release = remote.get('release_id')
    if local_release and remote_release and local_release != remote_release:
        return False, f'版本不同：本機 {local_release}，worker {remote_release}。'
    if local_commit != remote_commit:
        return False, f'版本不同：本機 {local_commit[:7]}，worker {remote_commit[:7]}。'
    if remote_protocol is None:
        return False, 'worker 未回報協定版本，需更新到支援版本回報的後端。'
    if local_protocol is not None and local_protocol != remote_protocol:
        return False, f'協定不同：本機 {local_protocol}，worker {remote_protocol}。'
    if remote.get('dirty'):
        return False, f'worker 版本 {remote_commit[:7]} 含未提交變更。'
    if local.get('dirty'):
        return False, f'commit 相同（{local_commit[:7]}），但本機有未提交的 scripts／schemas 變更。'
    return True, f'版本一致：{local_commit[:7]}。'


def status_rows(peers):
    """查詢多個節點的版本，單一節點失敗不中止其他人。

    Args:
        peers: SSH 管理別名清單。

    Returns:
        (本機版本, rows)；rows 每項含 peer、worker、consistent、message 與 error。"""
    local = read_version(Path(__file__).resolve().parent)
    rows = []
    for peer in peers:
        try:
            reply = _exchange(peer, {"operation": "capabilities"})
            worker = reply.get("worker_version")
            consistent, message = version_status(local, worker)
            rows.append({"peer": peer, "worker": worker, "consistent": consistent,
                         "message": message, "error": None})
        except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as error:
            rows.append({"peer": peer, "worker": None, "consistent": False,
                         "message": f"查詢失敗：{error}", "error": type(error).__name__})
    return local, rows


def print_status_table(local, rows):
    """以可掃讀的格式輸出批次版本狀態。"""
    print(f"本機 {_describe_version(local)}")
    width = max([len("節點")] + [len(row["peer"]) for row in rows])
    print(f"{'節點':<{width}}  結果  worker")
    for row in rows:
        state = "OK" if row["consistent"] else "FAIL"
        print(f"{row['peer']:<{width}}  {state:<4}  {_describe_version(row['worker'])}")
        print(f"{'':<{width}}        {row['message']}")


def _save(reply, output):
    """在新的本機目錄保存對端日誌、產物與結果，供後續查閱。"""
    result = reply["result"]
    directory = Path(tempfile.mkdtemp(prefix="openbuildnet-", dir=output)).resolve()
    log = directory / "build.log"
    log.write_bytes(base64.b64decode(result["log"], validate=True))
    result["log"] = str(log)
    if result["artifact"]:
        artifact = result["artifact"]
        target = directory / "artifacts" / openbuildnet.filename(artifact["name"])
        target.parent.mkdir()
        target.write_bytes(base64.b64decode(artifact["contents"], validate=True))
        result["artifact"] = str(target)
    (directory / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


def main():
    """處理節點 CLI 操作，將接收、提交及監看結果轉成退出碼。"""
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    receive = commands.add_parser("receive")
    receive.add_argument("--caller-id")
    receive.add_argument("--policy", type=Path)
    receive.add_argument("--schema-directory", type=Path)
    commands.add_parser("capabilities").add_argument("peer")
    commands.add_parser("diagnostics").add_argument("peer")
    history = commands.add_parser("history")
    history.add_argument("peer")
    history.add_argument("--limit", type=int, default=20)
    status = commands.add_parser("status")
    status.add_argument("peer", nargs="?")
    status.add_argument("--all", action="store_true",
                        help="查詢 config/dashboard.toml 的全部節點")
    status.add_argument("--config", default=str(nodes_config.CONFIG))
    status.add_argument("--json", action="store_true")
    commands.add_parser("monitor")
    submit = commands.add_parser("submit")
    submit.add_argument("peer")
    submit.add_argument("task", type=Path)
    submit.add_argument("--platform", required=True)
    submit.add_argument("--output", type=Path, help="結果目錄，預設為專案 data/runs")
    invoke = commands.add_parser("invoke")
    invoke.add_argument("peer")
    invoke.add_argument("request", type=Path)
    invoke.add_argument("--output", type=Path, help="結果目錄，預設為專案 data/runs")
    args = parser.parse_args()
    try:
        if args.action == "monitor":
            openbuildnet.STATE.mkdir(parents=True, exist_ok=True)
            resources = _measure_resources()
            if resources is None:
                raise ValueError("the worker monitor requires Linux")
            with closing(sqlite3.connect(openbuildnet.STATE / "peer-monitor.sqlite3", timeout=0)) as owner:
                owner.execute("BEGIN EXCLUSIVE")
                with _monitor_resources(openbuildnet.STATE / "peer-health.json",
                                        {"role": "worker"}, resources, _system_reserves(), idle=True) as report:
                    if report is None:
                        raise ValueError("worker resource monitor did not start")
                    while True:
                        time.sleep(1)
                        if "error" in report:
                            raise ValueError(report["error"])
        if args.action == "receive":
            raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
            if len(raw) > MAX_REQUEST:
                raise ValueError("request exceeds 1 MiB")
            request = json.loads(raw)
            if args.caller_id or (isinstance(request, dict) and "message_type" in request):
                if args.policy is None or args.schema_directory is None:
                    reply = {"accepted": False, "reason": "receiver_not_configured"}
                else:
                    from authorized_receiver import receive_authorized
                    reply = receive_authorized(
                        request, args.caller_id, args.policy, args.schema_directory,
                        openbuildnet.STATE, _receive, _encode_result,
                    )
            else:
                reply = _receive(request)
        else:
            if args.action == "status":
                peers = nodes_config.command_peers(args.peer, args.all, args.config)
                local, rows = status_rows(peers)
                if args.json:
                    print(json.dumps({"local": local, "nodes": rows},
                                     ensure_ascii=False, indent=2))
                elif len(rows) == 1 and not args.all:
                    print(f'本機 {_describe_version(local)}')
                    print(f'worker {_describe_version(rows[0]["worker"])}')
                    print(rows[0]["message"])
                else:
                    print_status_table(local, rows)
                return 1 if any(not row["consistent"] for row in rows) else 0
            if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", args.peer):
                raise ValueError("expected an SSH host alias or user@host")
            request = {"operation": args.action}
            if args.action == "history":
                request["limit"] = args.limit
            if args.action in ("submit", "invoke"):
                if args.output is None:
                    args.output = Path(__file__).resolve().parents[1] / "data" / "runs"
                    args.output.mkdir(parents=True, exist_ok=True)
                if not args.output.is_dir():
                    raise ValueError("output directory must exist")
            if args.action == "invoke":
                request = json.loads(args.request.read_text(encoding="utf-8-sig"))
            if args.action == "submit":
                request.update(platform=args.platform, image=openbuildnet.IMAGE,
                               task=json.loads(args.task.read_text(encoding="utf-8-sig")))
            reply = _exchange(args.peer, request)
            if args.action in ("submit", "invoke") and reply["accepted"] and "result" in reply:
                _save(reply, args.output)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError,
            sqlite3.Error, subprocess.SubprocessError) as error:
        parser.exit(2, f"{error}\n")
    print(json.dumps(reply, indent=2))
    if args.action in ("submit", "invoke"):
        return int(not reply["accepted"] or reply.get("result", {}).get("status", "succeeded") != "succeeded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
