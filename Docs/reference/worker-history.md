# Worker 派工歷史

`history` 是 worker 端的唯讀查詢，回傳有界的任務摘要與最近紀錄。它不透過 Dashboard 執行，也不建立新任務。

## 查詢

```powershell
python scripts/openbuildnet_peer.py history build-arch --limit 20
```

`limit` 限制為 1～200；回覆包含 `summary` 統計、`items` 最近紀錄與目前 `active_task`。

```text
openbuildnet.worker-history.v1
```

## 資料來源

Worker 在任務完成時把摘要寫入：

```text
~/OpenBuildNet/tasks/worker-history.ndjson
```

Windows 本機使用 `LOCALAPPDATA` 下的 `OpenBuildNet/tasks`；Linux worker 使用登入帳號家目錄。

首次寫入時，會從尚未有歷史紀錄的 `tasks/<task_id>/result.json` 回填 `legacy` 摘要；舊紀錄缺少的精確耗時或輸入大小不會被推測。

帳本最多保留 1000 筆或 1 MiB，超過時刪除最舊紀錄並回報 `truncated=true`。目前不在帳本保存命令、日誌或產物內容，只保存 task ID、狀態、時間、耗時、bytes、錯誤與清理錯誤。

## 欄位邊界

- `total`、`succeeded`、`failed`、`timed_out`：帳本目前保留的任務。
- `last_24h`、`last_7d`：以結束時間或寫入時間計算。
- `duration_p50_seconds`、`duration_p95_seconds`：只使用可計算的精確耗時；`legacy` 不計入。
- `input_bytes`、`artifact_bytes`、`log_bytes`：已知值總和；舊紀錄缺少時不計入。
- `legacy`：由舊 `result.json` 回填的筆數。
- `truncated`：帳本已因上限截斷；UI 不得把它描述成「全部歷史」。
- `active_task`：目前執行中的任務由 `peer-active.json` 提供，不會重複寫入歷史。

## 限制

這是 Phase 1 的 worker 契約；Dashboard 的「派工歷史」頁同時會顯示本機 `data/runs/macos-probe` 的 macOS 建構結果，但那一段來自本機任務索引，不是 worker 的 `worker-history.ndjson`。舊 dashboard process 的 `/api/status` 沒有 `history` feature 時，前端只顯示本機 macOS 歷史與重啟提示，不呼叫 endpoint。`history` 目前走 SSH 的既有 `receive` 入口，尚未擴充授權政策的 operations 枚舉，因此不等同已授權的服務操作。

本次沒有可用的 Arch worker：`build-arch` 與 `build-macos` 是同一台機器，目前跑 macOS；遠端實機 history 要等切回 Arch 或使用另一台 Linux worker。
