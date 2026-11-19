"""接收已授權的根建構請求，透過持久收據防止重複執行。"""
from contextlib import closing
import hashlib
import json
import sqlite3

from build_authorization import AuthorizationError, prepare_request


def receive_authorized(request, caller_id, policy_path, schema_directory, state, execute, encode_result):
    """查證授權後執行一次，重送請求則使用既有收據。

        Args:
            request: 已解析的契約封包。
            caller_id: 強制命令綁定的身分。
            policy_path: 可信接收端政策的路徑。
            schema_directory: 可信 Schema 目錄。
            state: 接收端狀態目錄。
            execute: 支援 before_accept 重新查證的既有接收函式。
            encode_result: 將持久結果轉成回傳格式的函式。

        Returns:
            接受結果或穩定拒絕原因。未完成的收據保持待查證狀態，
            避免程序中斷後自動重複執行。"""
    try:
        prepared = prepare_request(request, caller_id, policy_path, schema_directory)
    except AuthorizationError as error:
        return {"accepted": False, "reason": str(error)}
    except ImportError:
        return {"accepted": False, "reason": "validation_unavailable"}

    state.mkdir(parents=True, exist_ok=True)
    database_path = state / "authorized-requests.sqlite3"
    try:
        normalized = json.dumps(
            request, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False,
        )
    except (ValueError, TypeError):
        return {"accepted": False, "reason": "invalid_request"}
    fingerprint = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    key = (caller_id, request["request_id"])
    with closing(sqlite3.connect(database_path, timeout=2)) as database:
        database.execute(
            "CREATE TABLE IF NOT EXISTS requests (caller TEXT, request_id TEXT, fingerprint TEXT, "
            "reply TEXT, task_id TEXT, PRIMARY KEY (caller, request_id))"
        )
        database.execute("BEGIN IMMEDIATE")
        row = database.execute(
            "SELECT fingerprint, reply, task_id FROM requests WHERE caller = ? AND request_id = ?", key,
        ).fetchone()
        if row:
            if row[0] != fingerprint:
                return {"accepted": False, "reason": "request_id_conflict"}
            if row[1] is None:
                return {"accepted": False, "reason": "execution_unresolved"}
            reply = json.loads(row[1])
            if row[2] is not None:
                try:
                    persisted = json.loads((state / row[2] / "result.json").read_text(encoding="utf-8"))
                    reply["result"] = encode_result(persisted)
                except (OSError, ValueError):
                    return {"accepted": False, "reason": "result_unavailable"}
            return reply
        database.execute("INSERT INTO requests VALUES (?, ?, ?, NULL, NULL)", (*key, fingerprint))
        database.commit()

    def recheck():
        """在接單鎖內重新載入授權，防止初次檢查後政策已遭撤銷或變更。"""
        try:
            current = prepare_request(request, caller_id, policy_path, schema_directory)
        except AuthorizationError as error:
            return {"accepted": False, "reason": str(error)}
        prepared.clear()
        prepared.update(current)
        return None

    reply = execute(prepared, before_accept=recheck)
    if prepared["operation"] == "diagnostics" and "accepted" not in reply:
        reply = {"accepted": True, "diagnostics": reply}
    reply.update(contract_version="0.1-draft1", request_id=request["request_id"])
    receipt = {name: value for name, value in reply.items() if name != "result"}
    task_id = reply.get("result", {}).get("task_id")
    with closing(sqlite3.connect(database_path, timeout=2)) as database:
        database.execute(
            "UPDATE requests SET reply = ?, task_id = ? WHERE caller = ? AND request_id = ?",
            (json.dumps(receipt), task_id, *key),
        )
        database.commit()
    return reply
