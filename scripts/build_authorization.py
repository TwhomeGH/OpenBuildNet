"""依管理員維護的本地授權紀錄，驗證根建構請求的身分與操作範圍。"""
import json
from datetime import datetime, timezone

from contract_validation import validator_for
import openbuildnet


class AuthorizationError(ValueError):
    """可直接回傳給呼叫者的拒絕原因，避免暴露本地政策細節。"""


def _utc(value):
    """解析已通過格式驗證的 UTC 時間，將不支援的時間轉成明確拒絕原因。"""
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise AuthorizationError("invalid_time") from None


def prepare_request(request, caller_id, policy_path, schema_directory):
    """查證請求授權，準備交給既有建構執行器的操作。

        Args:
            request: 已解析的 service_request 封包。
            caller_id: SSH 強制命令綁定的身分。
            policy_path: 管理員維護的接收端政策。
            schema_directory: 可信的本機 Schema 目錄。

        Returns:
            帶有建構授權期限的操作資料。

        Raises:
            AuthorizationError: 身分、格式、政策、授權或範圍檢查失敗。"""
    if not caller_id:
        raise AuthorizationError("unauthenticated")
    if not isinstance(request, dict) or request.get("message_type") != "service_request":
        raise AuthorizationError("invalid_request")
    if request.get("contract_version") != "0.1-draft1":
        raise AuthorizationError("unsupported_contract_version")
    if not validator_for(schema_directory / "service-request.schema.json").is_valid(request):
        raise AuthorizationError("invalid_request")
    if request["caller_id"] != caller_id:
        raise AuthorizationError("identity_mismatch")
    try:
        policy = json.loads(policy_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise AuthorizationError("policy_unavailable") from None
    if not validator_for(schema_directory / "build-policy.schema.json").is_valid(policy):
        raise AuthorizationError("invalid_policy")
    identities = [(grant["issuer_id"], grant["grant_id"]) for grant in policy["grants"]]
    if len(identities) != len(set(identities)):
        raise AuthorizationError("invalid_policy")
    target = request["target"]
    if target["node_id"] != policy["node_id"] or target["service_id"] != policy["service_id"]:
        raise AuthorizationError("wrong_target")
    if target["service_type"] != "build.runner":
        raise AuthorizationError("unsupported_service")
    if target["service_version"] != policy["service_version"]:
        raise AuthorizationError("unsupported_service_version")
    if request["policy_revision"] != policy["policy_revision"]:
        raise AuthorizationError("policy_changed")

    reference = request["authorization"]
    if reference["issuer_id"] not in policy["trusted_issuers"]:
        raise AuthorizationError("untrusted_issuer")
    grant = next((grant for grant in policy["grants"]
                  if (grant["issuer_id"], grant["grant_id"]) ==
                  (reference["issuer_id"], reference["grant_id"])), None)
    if grant is None:
        raise AuthorizationError("grant_not_found")
    if grant["revision"] != reference["revision"]:
        raise AuthorizationError("grant_changed")
    if grant["subject_id"] != caller_id:
        raise AuthorizationError("unauthorized")
    if grant["revoked"]:
        raise AuthorizationError("grant_revoked")
    now = datetime.now(timezone.utc)
    submitted, expires = _utc(request["submitted_at"]), _utc(request["expires_at"])
    starts, ends = _utc(grant["valid_from"]), _utc(grant["valid_until"])
    if submitted >= expires:
        raise AuthorizationError("invalid_request")
    if starts >= ends:
        raise AuthorizationError("invalid_policy")
    if not submitted <= now < expires:
        raise AuthorizationError("request_expired_or_not_yet_valid")
    if not starts <= now < ends:
        raise AuthorizationError("grant_expired_or_not_yet_valid")
    if request["required_extensions"]:
        raise AuthorizationError("unsupported_extension")
    delegation = request["delegation"]
    limits = request["limits"]
    if (delegation["depth"] != 0 or delegation["root_request_id"] != request["request_id"]
            or limits["max_delegation_depth"] != 0 or limits["allowed_targets"]):
        raise AuthorizationError("unsupported_delegation")
    if request["input_refs"]:
        raise AuthorizationError("unsupported_input_reference")
    if limits["max_attempts"] != 1:
        raise AuthorizationError("unsupported_retry")
    operation = request["operation"]
    if operation not in policy["operations"] or operation not in grant["operations"]:
        raise AuthorizationError("unauthorized_operation")
    if operation == "diagnostics":
        if request["parameters"]:
            raise AuthorizationError("invalid_parameters")
        return {"operation": "diagnostics"}
    if operation != "submit" or set(request["parameters"]) != {"task"}:
        raise AuthorizationError("invalid_parameters")
    task = request["parameters"]["task"]
    if not validator_for(schema_directory / "build-task.schema.json").is_valid(task):
        raise AuthorizationError("invalid_task")
    if task["input"] and not grant["allow_inline_input"]:
        raise AuthorizationError("unauthorized_input")
    if type(task["timeout_seconds"]) is not int or any("\0" in arg for arg in task["command"]):
        raise AuthorizationError("invalid_task")
    try:
        for name in (*task["input"], task["artifact"]):
            openbuildnet.filename(name)
    except ValueError:
        raise AuthorizationError("invalid_task") from None
    if sum(len(value.encode("utf-8")) for value in task["input"].values()) > openbuildnet.MAX_INPUT_BYTES:
        raise AuthorizationError("input_limit_exceeded")
    task = {**task, "timeout_seconds": int(min(task["timeout_seconds"], limits["timeout_seconds"],
                                             grant["max_timeout_seconds"]))}
    return {"operation": "submit", "platform": policy["platform"], "image": openbuildnet.IMAGE,
            "task": task, "_execution_deadline": min(expires, ends).timestamp()}
