"""驗證受限接收端的授權邊界、身分綁定與重送保護。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from authorized_receiver import receive_authorized
import openbuildnet_peer as peer

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "schemas"


class BuildAuthorizationTests(unittest.TestCase):
    def setUp(self):
        """建立當下有效的政策與隔離狀態，模擬 Docker 及建構結果。"""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        self.policy_path = self.state / "policy.json"
        self.policy = json.loads((ROOT / "examples/policies/build-receiver.json").read_text(encoding="utf-8"))
        self.request = json.loads((ROOT / "examples/requests/build-submit.json").read_text(encoding="utf-8"))
        now = datetime.now(timezone.utc)
        starts = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
        ends = (now + timedelta(minutes=5)).isoformat().replace("+00:00", "Z")
        self.policy["grants"][0].update(valid_from=starts, valid_until=ends)
        self.request.update(submitted_at=starts, expires_at=ends, input_refs=[])
        self.write_policy()
        self.addCleanup(patch.stopall)
        patch.object(peer.openbuildnet, "STATE", self.state).start()
        patch.object(peer, "_measure_resources", return_value=None).start()
        self.docker = patch.object(
            peer.openbuildnet, "docker", return_value=SimpleNamespace(stdout="linux/amd64"),
        ).start()
        self.run = patch.object(peer.openbuildnet, "run", side_effect=self.fake_run).start()

    def write_policy(self):
        """發布本案例政策，供接收端重新載入並驗證修訂或撤銷。"""
        self.policy_path.write_text(json.dumps(self.policy), encoding="utf-8")

    def fake_run(self, task, *, task_id, execution_deadline=None):
        """產生與執行器相同的本機結果檔，避免單元測試依賴容器。"""
        directory = self.state / task_id
        directory.mkdir()
        log = directory / "build.log"
        log.write_text("build-complete\n", encoding="utf-8")
        result = {"task_id": task_id, "status": "succeeded", "exit_code": 0,
                  "log": str(log), "artifact": None}
        (directory / "result.json").write_text(json.dumps(result), encoding="utf-8")
        return result

    def receive(self, request=None, *, caller="node:example-submitter", execute=peer._receive):
        """以可控制的身分呼叫受限接收端，供授權與重送案例共用。"""
        return receive_authorized(
            self.request if request is None else request, caller, self.policy_path,
            SCHEMAS, self.state, execute, peer._encode_result,
        )

    def test_authorized_result_replay_and_conflict(self):
        """確認同一請求只執行一次，並拒絕相同 ID 搭配不同內容。"""
        first = self.receive()
        self.assertTrue(first["accepted"])
        self.assertEqual(first, self.receive())
        self.assertEqual(self.run.call_count, 1)
        changed = deepcopy(self.request)
        changed["parameters"]["task"]["command"] = ["echo", "changed"]
        self.assertEqual(self.receive(changed)["reason"], "request_id_conflict")
        self.assertEqual(self.run.call_count, 1)
        self.assertLessEqual(self.run.call_args.kwargs["execution_deadline"],
                             datetime.now(timezone.utc).timestamp() + 300)

    def test_identity_schema_target_and_scope_denials(self):
        """確認不符身分、格式、目標及範圍的請求在呼叫 Docker 前被拒絕。"""
        self.assertEqual(self.receive(caller=None)["reason"], "unauthenticated")
        self.assertEqual(self.receive(caller="node:other")["reason"], "identity_mismatch")
        cases = []
        wrong_node = deepcopy(self.request)
        wrong_node["target"]["node_id"] = "node:other"
        cases.append((wrong_node, "wrong_target"))
        revision = deepcopy(self.request)
        revision["policy_revision"] = "stale"
        cases.append((revision, "policy_changed"))
        issuer = deepcopy(self.request)
        issuer["authorization"]["issuer_id"] = "authority:untrusted"
        cases.append((issuer, "untrusted_issuer"))
        inline_grant = deepcopy(self.request)
        inline_grant["authorization"]["allow_all"] = True
        cases.append((inline_grant, "invalid_request"))
        delegated = deepcopy(self.request)
        delegated["delegation"].update(depth=1, parent_request_id="request:parent")
        cases.append((delegated, "unsupported_delegation"))
        refs = deepcopy(self.request)
        refs["input_refs"] = ["snapshot:unsupported"]
        cases.append((refs, "unsupported_input_reference"))
        expired = deepcopy(self.request)
        expired["submitted_at"] = "2020-01-01T00:00:00Z"
        expired["expires_at"] = "2020-01-02T00:00:00Z"
        cases.append((expired, "request_expired_or_not_yet_valid"))
        cases.append(({"operation": "submit"}, "invalid_request"))
        for request, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(self.receive(request)["reason"], reason)
        self.docker.assert_not_called()
        self.run.assert_not_called()

    def test_grant_revocation_expiry_and_operation_scope(self):
        """驗證撤銷、期限、操作、輸入及授權主體的拒絕條件。"""
        for changes, reason in (
            ({"revoked": True}, "grant_revoked"),
            ({"valid_from": "2020-01-01T00:00:00Z", "valid_until": "2020-01-02T00:00:00Z"},
             "grant_expired_or_not_yet_valid"),
            ({"operations": ["diagnostics"]}, "unauthorized_operation"),
            ({"allow_inline_input": False}, "unauthorized_input"),
            ({"subject_id": "node:other"}, "unauthorized"),
            ({"revision": "new"}, "grant_changed"),
        ):
            original = deepcopy(self.policy)
            self.policy["grants"][0].update(changes)
            self.write_policy()
            self.assertEqual(self.receive()["reason"], reason)
            self.policy = original
        self.docker.assert_not_called()
        self.run.assert_not_called()

    def test_revoke_between_initial_validation_and_acceptance(self):
        """確認初次驗證後撤銷授權，仍會在接單鎖內被重新攔下。"""
        def revoke_and_execute(prepared, *, before_accept):
            self.policy["grants"][0]["revoked"] = True
            self.write_policy()
            return peer._receive(prepared, before_accept=before_accept)

        self.assertEqual(self.receive(execute=revoke_and_execute)["reason"], "grant_revoked")
        self.run.assert_not_called()

    def test_cached_results_require_current_authorization(self):
        """確認授權撤銷後也不能透過重送取得先前快取的結果。"""
        self.assertTrue(self.receive()["accepted"])
        self.policy["grants"][0]["revoked"] = True
        self.write_policy()
        self.assertEqual(self.receive()["reason"], "grant_revoked")
        self.assertEqual(self.run.call_count, 1)

    def test_duplicate_while_execution_is_unresolved(self):
        """確認執行尚未完成時重送請求，只回報待查證且不啟動第二份工作。"""
        started, finish = threading.Event(), threading.Event()

        def hold(prepared, *, before_accept):
            self.assertIsNone(before_accept())
            started.set()
            self.assertTrue(finish.wait(5))
            return {"accepted": False, "reason": "busy"}

        with ThreadPoolExecutor() as executor:
            pending = executor.submit(self.receive, execute=hold)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.receive(execute=hold)["reason"], "execution_unresolved")
            finally:
                finish.set()
            self.assertEqual(pending.result()["reason"], "busy")
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
