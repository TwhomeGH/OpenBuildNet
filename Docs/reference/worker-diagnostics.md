# 查詢 worker 是否能接單

Linux 接收端可設定 `OPENBUILDNET_MEMORY_WORKER_LIMIT_BYTES` 與 `OPENBUILDNET_DISK_WORKER_LIMIT_BYTES`（非負整數，未設表示無額外上限）。磁碟上限逐檔案系統套用。每池的 `effective_available_bytes` 取系統餘裕與剩餘配額的較小值，最低為零。占用單一名額時，以完整估算保守扣除承諾量（`reserved_bytes`）；狀態磁碟另從配額扣除歷史任務檔案的邏輯大小（`retained_bytes`）。歷史資料已反映在實測磁碟剩餘量。配額不足回報 `worker_quota_exceeded`。此限制作用於接單，工作區寫入硬上限仍待驗收。

診斷的 `resource_pools` 按 RAM 或檔案系統列出共用資源、實測可用量、系統保留量、單筆估算與扣除保留線後的 `headroom_bytes`。這個餘量尚未扣除 worker 配額或已承諾給任務的容量。必要量測不可用時整欄為 null，實際派工仍依 admission 判定。

從提交端使用已設定的管理用 SSH 別名查詢。受限金鑰的呼叫方式見[授權指南](../WindowsArchSSH.md)。

```powershell
python scripts/openbuildnet_peer.py diagnostics build-arch
```

CLI 送出 `{"operation":"diagnostics"}`。以下為 Arch 實測回覆節錄。

```json
{
  "available": 0,
  "admission": {"accepting": false, "reason": "cleanup_pending"},
  "active_task": {
    "task_id": "637fea0cd13142e791ed06af163ac5ae",
    "status": "cleanup_pending",
    "cleanup_error": "acceptance: simulated removal failure"
  }
}
```

較新版本的接收端另會回報程式版本：

```json
"worker_version": {"commit": "9dbbeeb…", "dirty": false,
                   "built_at": "2026-12-03T…", "source": "bundle"}
```

部署時讀取打包根目錄的 `version.json`；直接從 git 目錄執行時會查詢目前的 commit。`python scripts/openbuildnet_peer.py status <peer>` 會用 `capabilities` 比對本機與 worker；commit 不同、worker 未回報或本機 scripts／schemas 有未提交變更時回傳 1。

`runtime` 描述本次診斷請求的 process（PID、Python、executable、hostname、machine、cwd、是否在容器內）。接收端每次 SSH 連線執行一次，沒有長駐 PID；`monitor_service` 另外回報 systemd 使用者服務的 state、MainPID 與進入目前狀態的時間，`systemctl` 不可用時 state 為 `unknown`。

欄位與型別由程式註釋生成，見 [DiagnosticsReply](../reference/api/openbuildnet_peer.html#DiagnosticsReply) 與 [WorkerVersion](../reference/api/version_info.html#WorkerVersion)。這頁只記錄操作上的判讀：

- 派工前讀 `admission.accepting` 與 `admission.reason`。即使 `available` 有名額，資源保留線或配額仍可能阻止接單；提交時 worker 會在鎖內重新判定。
- `busy` 表示接單鎖被占用。
- `cleanup_pending` 表示接收程序取得鎖後仍有前次任務紀錄，而且容器仍存在或無法確認已清除。使用 `active_task.task_id` 核對容器名稱 `openbuildnet-<task_id>`，並查看 `cleanup_error`；確認容器消失後，下次查詢或派工會重新判定容量。

2026-11-29 在 Arch 隔離目錄對測試任務注入移除失敗，保留真正的 Docker 容器。在另一條 SSH 連線啟動新的接收程序，診斷得到上述結果，新建構也收到 `{"accepted":false,"reason":"cleanup_pending"}`。移除該測試容器後，診斷回報一個名額、可接單及空的拒絕原因。再次提交成功並取得內容為 `OpenBuildNet` 加換行的 result.txt。本次涵蓋接收程序重啟，整機重開機另待驗收。
