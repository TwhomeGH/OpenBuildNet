"""有界 worker 派工歷史；保存任務摘要，不保存命令、日誌或產物內容。"""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
from typing import Any, TypedDict

SCHEMA = "openbuildnet.worker-history.v1"
LEDGER = "worker-history.ndjson"
MAX_RECORDS = 1000
MAX_BYTES = 1024 * 1024
TASK_ID = re.compile(r"[0-9a-f]{32}")


class HistoryItem(TypedDict, total=False):
    """單筆派工紀錄；legacy 表示由舊 result.json 回填、缺少精確耗時。"""

    task_id: str
    """32 位十六進位任務 ID。"""
    status: str
    """succeeded、failed、timed_out 或 unknown。"""
    started_at: str | None
    """任務開始時間（UTC ISO 8601）；legacy 可能為 None。"""
    ended_at: str | None
    """任務結束時間（UTC ISO 8601）；legacy 可能為 None。"""
    duration_seconds: float | None
    """任務耗時；legacy 或缺少時間時為 None。"""
    input_bytes: int | None
    """輸入快照大小；legacy 未知時為 None。"""
    artifact_bytes: int | None
    """產物大小；無法讀取時為 None。"""
    log_bytes: int | None
    """日誌大小；無法讀取時為 None。"""
    error: str | None
    """失敗原因；成功時為 None。"""
    cleanup_error: str | None
    """清理失敗原因；未發生時為 None。"""
    recorded_at: str
    """寫入歷史的時間（UTC ISO 8601）。"""
    legacy: bool
    """是否由舊 result.json 回填，而非完成時寫入。"""


class HistoryReply(TypedDict):
    """history 操作的 summary 與最近紀錄；items 最多為請求的 limit。"""

    schema: str
    """固定為 openbuildnet.worker-history.v1。"""
    generated_at: str
    """本次 summary 產生時間（UTC ISO 8601）。"""
    total: int
    """帳本保留的任務數。"""
    succeeded: int
    """成功任務數。"""
    failed: int
    """失敗任務數。"""
    timed_out: int
    """逾時任務數。"""
    legacy: int
    """由舊 result.json 回填、缺少精確欄位的任務數。"""
    last_24h: int
    """最近 24 小時完成的任務數。"""
    last_7d: int
    """最近 7 天完成的任務數。"""
    duration_p50_seconds: float | None
    """可計算耗時的 p50；沒有樣本時為 None。"""
    duration_p95_seconds: float | None
    """可計算耗時的 p95；沒有樣本時為 None。"""
    input_bytes: int
    """已知輸入 bytes 總和；legacy 未知不計入。"""
    artifact_bytes: int
    """已知產物 bytes 總和；無法讀取不計入。"""
    log_bytes: int
    """已知日誌 bytes 總和；無法讀取不計入。"""
    oldest_retained_at: str | None
    """帳本最舊紀錄時間；沒有紀錄時為 None。"""
    last_task_at: str | None
    """帳本最新任務時間；沒有紀錄時為 None。"""
    truncated: bool
    """帳本是否已因 1000 筆或 1 MiB 上限而截斷。"""
    items: list[HistoryItem]
    """最近任務，依結束／寫入時間新到舊。"""


def ledger_path(state):
    """回傳指定 worker 狀態目錄的歷史檔路徑。"""
    return Path(state) / LEDGER


def _time(value):
    """解析 UTC 時間字串；失敗時回傳 None。"""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _now():
    """回傳目前 UTC 時間。"""
    return datetime.now(timezone.utc).isoformat()


def _file_size(value):
    """讀取單一檔案大小；不存在或不可讀時回傳 None。"""
    try:
        path = Path(value)
        return path.stat().st_size if path.is_file() else None
    except (OSError, TypeError):
        return None


def _read(path):
    """讀取 JSONL 帳本，依 task ID 保留最後一筆；忽略損壞行。"""
    records = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return records
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict) and TASK_ID.fullmatch(str(record.get("task_id", ""))):
            records[record["task_id"]] = record
    return records


def _legacy_records(state):
    """從尚未寫入帳本的舊 result.json 回填摘要；不推測耗時。"""
    records = {}
    state = Path(state)
    try:
        entries = list(state.iterdir())
    except OSError:
        return records
    for directory in entries:
        if not directory.is_dir() or not TASK_ID.fullmatch(directory.name):
            continue
        try:
            result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(result, dict) or result.get("status") in (None, "running"):
            continue
        artifact = _file_size(result.get("artifact")) if result.get("artifact") else None
        log = _file_size(result.get("log")) if result.get("log") else None
        records[directory.name] = {
            "task_id": directory.name,
            "status": result.get("status", "unknown"),
            "started_at": result.get("started_at"),
            "ended_at": result.get("ended_at"),
            "duration_seconds": result.get("elapsed_seconds"),
            "input_bytes": result.get("input_bytes"),
            "artifact_bytes": artifact,
            "log_bytes": log,
            "error": result.get("error"),
            "cleanup_error": result.get("cleanup_error"),
            "recorded_at": datetime.fromtimestamp(
                (directory / "result.json").stat().st_mtime, timezone.utc).isoformat(),
            "legacy": True,
        }
    return records


def _item(result):
    """把一次執行結果轉成固定歷史欄位。"""
    task_id = str(result.get("task_id", ""))
    if not TASK_ID.fullmatch(task_id):
        raise ValueError("invalid task ID for history")
    return {
        "task_id": task_id,
        "status": result.get("status", "unknown"),
        "started_at": result.get("started_at"),
        "ended_at": result.get("ended_at"),
        "duration_seconds": result.get("elapsed_seconds"),
        "input_bytes": result.get("input_bytes"),
        "artifact_bytes": _file_size(result.get("artifact")) if result.get("artifact") else None,
        "log_bytes": _file_size(result.get("log")) if result.get("log") else None,
        "error": result.get("error"),
        "cleanup_error": result.get("cleanup_error"),
        "recorded_at": _now(),
        "legacy": False,
    }


def _write(path, records):
    """原子寫入完整帳本；只用於首次回填或裁切。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    values = records.values() if isinstance(records, dict) else records
    lines = [json.dumps(record, ensure_ascii=False, separators=(",", ":"))
             for record in values]
    temp.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    temp.replace(path)


def _trim(path):
    """超過筆數或大小上限時，只保留最新紀錄。"""
    try:
        size = path.stat().st_size
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return
    if len(lines) <= MAX_RECORDS and size <= MAX_BYTES:
        return
    kept = []
    used = 0
    for line in reversed(lines):
        if len(kept) >= MAX_RECORDS or used + len(line) + 1 > MAX_BYTES:
            break
        kept.append(line)
        used += len(line) + 1
    _write(path, [json.loads(line) for line in reversed(kept) if line])


def record(state, result):
    """追加一筆完成紀錄；首次使用時回填既有 result.json 摘要。

    寫入失敗不應讓任務失敗，呼叫端負責捕捉例外。
    """
    path = ledger_path(state)
    if path.exists():
        _write(path, {**_read(path), result["task_id"]: _item(result)})
        _trim(path)
        return
    records = _legacy_records(state)
    records[result["task_id"]] = _item(result)
    _write(path, records)


def _percentile(values, fraction):
    """以最近 rank 方法計算百分位；沒有樣本時回傳 None。"""
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil(len(ordered) * fraction) - 1))
    return round(ordered[index], 3)


def summary(state, limit=20):
    """建立 worker 派工摘要與最近紀錄。

    Args:
        state: worker 任務狀態目錄。
        limit: 回傳的最近紀錄數，限制在 1～200。

    Returns:
        HistoryReply；帳本不存在時使用舊 result.json 回填，但不寫入檔案。
    """
    limit = max(1, min(200, int(limit)))
    path = ledger_path(state)
    records = _read(path) if path.exists() else _legacy_records(state)
    ordered = sorted(
        records.values(),
        key=lambda item: _time(item.get("ended_at")) or _time(item.get("recorded_at"))
        or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    durations = [float(item["duration_seconds"]) for item in records.values()
                 if isinstance(item.get("duration_seconds"), (int, float))]
    now = datetime.now(timezone.utc)
    recent = []
    for item in ordered[:limit]:
        recent.append({key: item.get(key) for key in (
            "task_id", "status", "started_at", "ended_at", "duration_seconds",
            "input_bytes", "artifact_bytes", "log_bytes", "error", "cleanup_error",
            "recorded_at", "legacy")})
    statuses = {}
    for item in records.values():
        status = item.get("status", "unknown")
        statuses[status] = statuses.get(status, 0) + 1
    times = [when for when in (
        _time(item.get("ended_at")) or _time(item.get("recorded_at"))
        for item in records.values()) if when is not None]
    oldest = min(times).isoformat() if times else None
    last = max(times).isoformat() if times else None
    return {
        "schema": SCHEMA,
        "generated_at": _now(),
        "total": len(records),
        "succeeded": statuses.get("succeeded", 0),
        "failed": statuses.get("failed", 0),
        "timed_out": statuses.get("timed_out", 0),
        "legacy": sum(1 for item in records.values() if item.get("legacy")),
        "last_24h": sum(1 for when in times if (now - when).total_seconds() <= 86400),
        "last_7d": sum(1 for when in times if (now - when).total_seconds() <= 7 * 86400),
        "duration_p50_seconds": _percentile(durations, 0.50),
        "duration_p95_seconds": _percentile(durations, 0.95),
        "input_bytes": sum(item["input_bytes"] for item in records.values()
                           if isinstance(item.get("input_bytes"), int)),
        "artifact_bytes": sum(item["artifact_bytes"] for item in records.values()
                              if isinstance(item.get("artifact_bytes"), int)),
        "log_bytes": sum(item["log_bytes"] for item in records.values()
                         if isinstance(item.get("log_bytes"), int)),
        "oldest_retained_at": oldest,
        "last_task_at": last,
        "truncated": path.exists() and (
            len(records) >= MAX_RECORDS or path.stat().st_size >= MAX_BYTES),
        "items": recent,
    }
