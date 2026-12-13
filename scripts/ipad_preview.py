"""LAN preview inbox. No task creation or worker access."""
from datetime import datetime, timezone
import hmac
import json
import secrets
import threading
import time
from uuid import UUID

from ipad_build_plan import GRAPH, require, selection, unique_object


def validate(raw):
    body = json.loads(raw, object_pairs_hook=unique_object)
    require(isinstance(body, dict) and set(body) == {
        "schema", "run_id", "selection", "depends_on"}, "preview fields")
    require(body["schema"] == "openbuildnet.ipad-preview.v1", "schema")
    run = body["run_id"]
    require(isinstance(run, str) and str(UUID(run)).upper() == run, "run_id")
    row = body["selection"]
    require(isinstance(row, dict) and set(row) == {
        "case", "actual", "expected_members", "requested", "status"}, "selection fields")
    plan = selection(row, GRAPH)
    require(body["depends_on"] == plan["depends_on"], "depends_on")
    return dict(plan, source_run_id=run, workspace="OpenBuildNetDemo", configuration="Debug",
                dispatchable=False, schema="openbuildnet.ipad-preview-receipt.v1")


class PreviewInbox:
    def __init__(self, directory):
        self.directory = directory
        self.lock = threading.Lock()
        self.revoke()

    def revoke(self):
        with self.lock:
            self.code = ""
            self.deadline = 0
            self.development = False
            self.peer = None

    def issue(self, development=False):
        with self.lock:
            self.code = secrets.token_hex(8)
            self.deadline = time.monotonic() + 300
            self.development = development
            self.peer = None
            return self.code

    def session_seconds(self):
        with self.lock:
            return max(0, int(self.deadline - time.monotonic())) if self.peer else 0

    def authorized(self, code, peer=None):
        return (bool(self.code) and time.monotonic() < self.deadline and code.isascii()
                and (self.peer is None or self.peer == peer)
                and hmac.compare_digest(self.code, code))

    def receive(self, code, raw, peer=None, supports_session=False):
        plan = validate(raw)
        with self.lock:
            if not self.authorized(code, peer):
                raise PermissionError("expired")
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory / f"{plan['source_run_id']}-{plan['case']}.json"
            if path.exists():
                receipt = json.loads(path.read_bytes())
                require({k: receipt[k] for k in plan} == plan, "conflicting request")
            else:
                receipt = dict(plan, received_at=datetime.now(timezone.utc).isoformat())
                with path.open("x", encoding="utf-8") as stream:
                    json.dump(receipt, stream, indent=2)
            if self.peer is None:
                if self.development and supports_session and peer:
                    self.peer = peer
                    self.code = secrets.token_hex(32)
                    self.deadline = time.monotonic() + 3600
                    # Only the first HTTP response carries the secret, never the saved receipt.
                    return dict(receipt, preview_session=self.code)
                self.code = ""
            return receipt

    def recent(self):
        with self.lock:
            files = sorted(self.directory.glob("*.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
            return [json.loads(path.read_bytes()) for path in files[:20]]
