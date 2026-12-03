"""驗證資源壓力、接單判定、事件排程與監看清理的回歸行為。"""
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import openbuildnet_peer as peer
from worker_events import LinuxResourceEvents

TEST_SETTINGS = {
    "active_seconds": 0.01, "pressure_seconds": 0.01, "full_seconds": 0.1,
    "event_seconds": 0.005, "recovery_seconds": 0, "recovery_margin_bytes": 0,
    "events_enabled": False,
}


def resources(memory_mib=1024):
    """提供模擬資源讀值，避免為測試實際耗盡主機 RAM 或磁碟。"""
    return {
        "memory": {"scope": "ram", "measurement_status": "ok",
                   "available_bytes": memory_mib * peer.MIB},
        "state_disk": {"scope": "disk", "measurement_status": "ok",
                       "available_bytes": 4096 * peer.MIB},
        "runtime_disk": {"scope": "disk", "measurement_status": "ok",
                         "available_bytes": 4096 * peer.MIB},
        "snapshot_disk": {"scope": "tmp", "measurement_status": "ok",
                          "available_bytes": 128 * peer.MIB},
    }


class ResourceMonitoringTests(unittest.TestCase):
    def test_disk_budget_charges_history_once(self):
        """確認歷史產物占用額度，現行任務以保留額計算，差一 byte 即拒絕。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / ("a" * 32) / "artifacts"
            directory.mkdir(parents=True)
            (directory / "result").write_bytes(b"abc")
            limit = 144 * peer.MIB + 3
            with patch.object(peer.openbuildnet, "STATE", root), patch.dict(
                peer.os.environ, OPENBUILDNET_DISK_WORKER_LIMIT_BYTES=str(limit)
            ):
                pools, rejection = peer._capacity_budget(resources(), peer.DEFAULT_RESERVES)
                assert pools is not None
                self.assertIsNone(rejection)
                self.assertEqual(pools["disk"]["effective_available_bytes"], limit - 3)
                (directory / "result").write_bytes(b"abcd")
                _, rejection = peer._capacity_budget(resources(), peer.DEFAULT_RESERVES)
                assert rejection is not None
                self.assertEqual(rejection["reason"], "worker_quota_exceeded")
                (root / "peer-active.json").write_text(json.dumps({"task_id": "a" * 32}))
                pools, _ = peer._capacity_budget(resources(), peer.DEFAULT_RESERVES, True)
                assert pools is not None
                self.assertEqual(pools["disk"]["reserved_bytes"], limit - 3)
                self.assertEqual(pools["disk"]["retained_bytes"], 0)

    def test_shared_pool_admission_boundary(self):
        """共用根磁碟只計一次容器需求與系統保留，差一 byte 即拒絕。"""
        readings = resources()
        for key in ("snapshot_disk", "state_disk", "runtime_disk", "containerd_disk"):
            readings[key] = dict(scope="disk", measurement_status="ok",
                                 available_bytes=(1024 + 16 + 16 + 128) * peer.MIB)
        self.assertIsNone(peer._resource_rejection(readings, peer.DEFAULT_RESERVES))
        readings["containerd_disk"]["available_bytes"] -= 1
        rejection = peer._resource_rejection(readings, peer.DEFAULT_RESERVES)
        assert rejection is not None
        self.assertEqual(rejection["reason"], "insufficient_disk")

    def test_cleanup_failure_blocks_until_container_absence_confirmed(self):
        """清理失敗後，新請求持續停接直到 Docker 成功確認容器不存在。"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            log = root / "build.log"
            log.write_bytes(b"done")
            result = {"cleanup_error": "remove failed", "log": str(log), "artifact": None}
            request = {"operation": "submit", "platform": "linux/amd64",
                       "image": peer.openbuildnet.IMAGE, "task": {}}
            with (
                patch.object(peer.openbuildnet, "STATE", root),
                patch.object(peer, "_measure_resources", return_value=None),
                patch.object(peer.openbuildnet, "run", return_value=result) as run,
                patch.object(peer.openbuildnet, "docker") as docker,
            ):
                platform = SimpleNamespace(stdout="linux/amd64")
                docker.return_value = platform
                self.assertTrue(peer._receive(request)["accepted"])
                marker = root / "peer-active.json"
                name = "openbuildnet-" + json.loads(marker.read_text())["task_id"]
                docker.side_effect = [platform, SimpleNamespace(stdout=name), platform,
                                      OSError("offline"), platform, SimpleNamespace(stdout="")]
                diagnostic = peer._receive({"operation": "diagnostics"})
                self.assertEqual(diagnostic["admission"]["reason"], "cleanup_pending")
                self.assertEqual(diagnostic["active_task"]["cleanup_error"], "remove failed")
                self.assertEqual(peer._receive(request)["reason"], "cleanup_pending")
                self.assertEqual(run.call_count, 1)
                self.assertTrue(peer._receive({"operation": "diagnostics"})["admission"]["accepting"])
                self.assertFalse(marker.exists())

    def test_event_storm_keeps_full_checks_and_closes_subscriptions(self):
        """確認事件合併不會延後完整核對，且重建訂閱會釋放舊描述符。"""
        instances = []

        class Subscriptions:
            send_events = True

            def __init__(self, enabled):
                self.poller = True
                self.sources = {1: "psi_memory"}
                self.errors = {}
                self.counts = {}
                self.memory_path = None
                self.memory_counts = {}
                self.stopped = threading.Event()
                self.closed = False
                instances.append(self)

            def wait(self, seconds):
                if not self.send_events:
                    self.stopped.wait(seconds)
                    return set()
                self.stopped.wait(min(seconds, 0.005))
                self.counts["psi_memory"] = self.counts.get("psi_memory", 0) + 1
                return {"psi_memory"}

            def wake(self):
                self.stopped.set()

            def close(self):
                self.closed = True

        settings = {**TEST_SETTINGS, "events_enabled": True, "full_seconds": 0.08,
                    "event_seconds": 0.02, "active_seconds": 1}
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(peer.openbuildnet, "STATE", Path(temporary)),
            patch.object(peer, "LinuxResourceEvents", Subscriptions),
            patch.object(peer, "_monitor_settings", return_value=settings),
            patch.object(peer, "_measure_resources", side_effect=resources) as full,
            patch.object(peer, "_refresh_resources", side_effect=lambda previous: resources()) as light,
        ):
            with peer._monitor_resources(Path(temporary) / "health.json", {}, resources(),
                                         peer.DEFAULT_RESERVES, idle=True) as report:
                deadline = time.monotonic() + 5
                while full.call_count < 2 and time.monotonic() < deadline:
                    time.sleep(0.005)
            self.assertGreaterEqual(full.call_count, 2)
            self.assertGreater(light.call_count, 1)
            assert report is not None, "此案例應建立資源監看報告"
            self.assertEqual(len(report["events"]), 1)
            self.assertGreater(report["event_counts"]["psi_memory"], light.call_count)
            self.assertTrue(all(subscription.closed for subscription in instances))
            Subscriptions.send_events = False
            full.reset_mock()
            light.reset_mock()
            with peer._monitor_resources(Path(temporary) / "health.json", {}, resources(),
                                         peer.DEFAULT_RESERVES, idle=True):
                deadline = time.monotonic() + 5
                while full.call_count < 2 and time.monotonic() < deadline:
                    time.sleep(0.005)
            self.assertGreaterEqual(full.call_count, 2)
            self.assertEqual(light.call_count, 1)  # 此次僅有停止時的最後量測。
            self.assertTrue(all(subscription.closed for subscription in instances))

    def test_idle_fallback_uses_short_polling(self):
        """確認事件不可用時改採短週期量測，避免空閒節點持續等待長間隔。"""
        settings = {**TEST_SETTINGS, "full_seconds": 60, "active_seconds": 0.02}
        with (
            tempfile.TemporaryDirectory() as temporary,
            patch.object(peer.openbuildnet, "STATE", Path(temporary)),
            patch.object(peer, "_monitor_settings", return_value=settings),
            patch.object(peer, "_refresh_resources", side_effect=lambda previous: resources()) as light,
        ):
            with peer._monitor_resources(Path(temporary) / "health.json", {}, resources(),
                                         peer.DEFAULT_RESERVES, idle=True) as report:
                deadline = time.monotonic() + 5
                while light.call_count < 2 and time.monotonic() < deadline:
                    time.sleep(0.005)
            self.assertGreaterEqual(light.call_count, 2)
            assert report is not None, "此案例應建立降級監看報告"
            self.assertEqual(report["mode"], "polling_fallback")
            self.assertIn("events", report["subscription_errors"])

    def test_pressure_recovery_and_result_persistence(self):
        """觀察任務執行中的資源狀態轉換，並確認恢復後能接受新請求。"""
        current = {"readings": resources()}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            active_path = root / "peer-active.json"

            def wait_for_health(status):
                deadline = time.monotonic() + 5
                active = {}
                while time.monotonic() < deadline:
                    try:
                        active = json.loads(active_path.read_text(encoding="utf-8"))
                    except (FileNotFoundError, PermissionError, ValueError):
                        # 原子替換的瞬間，Windows 讀取端可能暫時無法開啟檔案。
                        time.sleep(0.005)
                        continue
                    if active.get("resource_monitor", {}).get("latest", {}).get("status") == status:
                        return active
                    time.sleep(0.005)
                self.fail(f"monitor did not publish {status}: {active.get('resource_monitor')}")

            def run_task(task, *, task_id, execution_deadline=None):
                directory = root / task_id
                directory.mkdir()
                log = directory / "build.log"
                log.write_bytes(b"build-complete\n")
                if task.get("pressure"):
                    current["readings"] = resources(128)
                    wait_for_health("pressure")
                    observed = peer._receive({"operation": "diagnostics"})
                    self.assertFalse(observed["admission"]["accepting"])
                    self.assertEqual(observed["resource_health"]["status"], "pressure")
                    current["readings"] = resources()
                    wait_for_health("healthy")
                return {"task_id": task_id, "status": "succeeded", "exit_code": 0,
                        "log": str(log), "artifact": None}

            with (
                patch.object(peer.openbuildnet, "STATE", root),
                patch.object(peer.openbuildnet, "docker", return_value=SimpleNamespace(stdout="linux/amd64")),
                patch.object(peer.openbuildnet, "run", side_effect=run_task),
                patch.object(peer, "_measure_resources", side_effect=lambda: current["readings"]),
                patch.object(peer, "_refresh_resources", side_effect=lambda previous: current["readings"]),
                patch.object(peer, "_system_reserves", return_value=peer.DEFAULT_RESERVES),
                patch.object(peer, "_monitor_settings", return_value=TEST_SETTINGS),
            ):
                request = {"operation": "submit", "platform": "linux/amd64",
                           "image": peer.openbuildnet.IMAGE, "task": {"pressure": True}}
                reply = peer._receive(request)
                result = reply["result"]
                events = result["resource_monitor"]["events"]
                self.assertEqual([event["status"] for event in events],
                                 ["healthy", "pressure", "healthy"])
                saved = json.loads((root / result["task_id"] / "result.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["resource_monitor"], result["resource_monitor"])
                self.assertFalse(active_path.exists())

                current["readings"] = resources(128)
                rejected = peer._receive(request)
                self.assertEqual(rejected["reason"], "insufficient_memory")
                self.assertFalse(peer._receive({"operation": "diagnostics"})["admission"]["accepting"])
                current["readings"] = resources()
                self.assertTrue(peer._receive({"operation": "diagnostics"})["admission"]["accepting"])
                self.assertTrue(peer._receive({**request, "task": {}})["accepted"])

    def test_disk_pressure_and_unavailable_measurement(self):
        """驗證磁碟保留線與新任務需求分別判定，避免僅有系統餘裕就誤接單。"""
        readings = resources()
        readings["state_disk"]["available_bytes"] = 1023 * peer.MIB
        health = peer._resource_health(readings, peer.DEFAULT_RESERVES)
        self.assertEqual(health["reason"], "insufficient_disk")
        readings["state_disk"]["available_bytes"] = 1024 * peer.MIB
        self.assertEqual(peer._resource_health(readings, peer.DEFAULT_RESERVES)["status"], "healthy")
        rejection = peer._resource_rejection(readings, peer.DEFAULT_RESERVES)
        assert rejection is not None, "剩餘空間不足時應回傳拒絕原因"
        self.assertEqual(rejection["reason"], "insufficient_disk")
        readings["memory"].update(measurement_status="unknown", available_bytes=None)
        self.assertEqual(peer._resource_health(readings, peer.DEFAULT_RESERVES)["status"], "unknown")

    def test_monitor_failure_is_visible(self):
        """確認量測失敗會回報 unknown，避免把先前健康讀值當成最新狀態。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "active.json"
            with (
                patch.object(peer.openbuildnet, "STATE", Path(temporary)),
                patch.object(peer, "_measure_resources", side_effect=OSError("probe failed")),
                patch.object(peer, "_refresh_resources", side_effect=OSError("probe failed")),
                patch.object(peer, "_monitor_settings", return_value=TEST_SETTINGS),
                peer._monitor_resources(path, {"task_id": "test"}, resources(),
                                        peer.DEFAULT_RESERVES) as report,
            ):
                assert report is not None, "此案例應建立可記錄失敗的監看報告"
                deadline = time.monotonic() + 5
                while "error" not in report and time.monotonic() < deadline:
                    time.sleep(0.005)
            assert report is not None, "監看結束後仍應保留報告"
            self.assertEqual(report["error"], "probe failed")
            self.assertEqual(report["latest"]["status"], "unknown")
            self.assertEqual(report["latest"]["reason"], "monitor_failed")

    def test_transient_snapshot_write_failure_keeps_monitoring(self):
        """快照檔短暫被鎖住時不終止監看，下一輪仍會發布讀值。"""
        current = {"readings": resources()}
        original_write = peer._write_json
        attempts = {"count": 0}

        def flaky_write(path, value):
            """第二次寫入模擬 Windows 讀取端暫時禁止替換。"""
            attempts["count"] += 1
            if attempts["count"] == 2:
                raise PermissionError("snapshot locked")
            original_write(path, value)

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "active.json"
            with (
                patch.object(peer, "_measure_resources", side_effect=lambda: current["readings"]),
                patch.object(peer, "_refresh_resources", side_effect=lambda previous: current["readings"]),
                patch.object(peer, "_monitor_settings", return_value=TEST_SETTINGS),
                patch.object(peer, "_write_json", side_effect=flaky_write),
                peer._monitor_resources(path, {"task_id": "test"}, resources(),
                                        peer.DEFAULT_RESERVES) as report,
            ):
                assert report is not None, "此案例應建立監看報告"
                deadline = time.monotonic() + 5
                while attempts["count"] < 3 and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertGreaterEqual(attempts["count"], 3)
                self.assertNotIn("error", report)
                self.assertIsNotNone(report.get("latest"))
            self.assertTrue(path.exists(), "後續寫入應恢復並留下快照")

    def test_recovery_requires_margin_and_stable_time(self):
        """確認新的 SSH 請求仍遵守持久保存的資源恢復觀察期。"""
        settings = {**TEST_SETTINGS, "recovery_seconds": 30, "recovery_margin_bytes": 64 * peer.MIB}
        with tempfile.TemporaryDirectory() as temporary, patch.object(
            peer.openbuildnet, "STATE", Path(temporary)
        ):
            with patch.object(peer.time, "time", return_value=100):
                self.assertTrue(peer._admission_gate(resources(128), peer.DEFAULT_RESERVES, settings)["paused"])
            with patch.object(peer.time, "time", return_value=110):
                self.assertIsNone(peer._admission_gate(resources(300), peer.DEFAULT_RESERVES, settings)["recovery_since"])
                self.assertTrue(peer._admission_gate(resources(), peer.DEFAULT_RESERVES, settings)["paused"])
            with patch.object(peer.time, "time", return_value=139):
                self.assertTrue(peer._admission_gate(resources(), peer.DEFAULT_RESERVES, settings)["paused"])
            with patch.object(peer.time, "time", return_value=140):
                self.assertFalse(peer._admission_gate(resources(), peer.DEFAULT_RESERVES, settings)["paused"])

    @unittest.skipUnless(peer.sys.platform == "linux", "需要 Linux inotify")
    def test_memory_event_counts_survive_subscription_rebind(self):
        """確認重建訂閱後延續計數基準，同一個 OOM 事件只記錄一次。"""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "memory.events"
            path.write_text("max 2\noom 1\noom_kill 1\n", encoding="ascii")
            first = LinuxResourceEvents(enabled=False)
            second = LinuxResourceEvents(enabled=False)
            try:
                first.watch_memory(path)
                baseline = dict(first.memory_counts)
                counts = dict(first.counts)
                first.close()
                second.counts.update(counts)
                second.watch_memory(path, baseline)
                self.assertEqual(second.counts, counts)
                path.write_text("max 3\noom 2\noom_kill 2\n", encoding="ascii")
                self.assertIn("memory_events", second.wait(1))
                self.assertEqual(second.counts["memory_events.oom_kill"], 2)
            finally:
                first.close()
                second.close()


if __name__ == "__main__":
    unittest.main()
