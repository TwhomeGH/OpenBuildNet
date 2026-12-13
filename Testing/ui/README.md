# 瀏覽器 UI 檢查

使用已安裝的 Google Chrome（`channel: chrome`，不另外下載瀏覽器）檢查設備監控、任務與全局總覽頁。需要 Node.js 與 Chrome；這不是 pytest 的一部分，改動 `web/` 或 `/api/status` 後手動執行。節點由 `config/dashboard.toml` 提供；取樣與總覽檢查預期至少一個 worker 列，請確認 `peers` 包含 `build-arch`。

```powershell
npm install --prefix Testing/ui
python scripts/dashboard.py --port 18621
node Testing/ui/dashboard_sampling_check.js --url http://127.0.0.1:18621
```

檢查頁首的畫面讀取時間、頁尾取樣週期、每個 worker 的取樣狀態與版本列、本機版本列、倒數遞減，以及展開的診斷面板能否撐過 3 秒重繪。證據包含 `screenshot.png`、`observations.json` 與摘要 `README.md`，預設寫到 `data/runs/<UTC>-dashboard-ui/`，保留在本機供事後追查；需要其他位置時加 `--output`。用 `--width`／`--height` 可驗證 iPad 與手機的設備頁。

LAN token 面板另外用 `dashboard_lan_check.js` 驗證；需要以 `--host 0.0.0.0` 啟動的 dashboard，腳本會從主機頁面取得含 token 的網址，再用它開第二個瀏覽器分頁模擬平板：

```powershell
python scripts/dashboard.py --port 18630 --host 0.0.0.0
node Testing/ui/dashboard_lan_check.js --url http://127.0.0.1:18630
```

它檢查主機頁面的網址、複製與重新產生按鈕、輪替後網址更新與提示，以及平板頁面不再取得 token 或輪替按鈕。重新產生的 POST 由瀏覽器攔截回覆，不會改動實際 token；截圖與紀錄中的 token 已遮蔽。

全局總覽用 `dashboard_overview_check.js` 檢查頁首、摘要、六個節點欄位、最近結果列、安全間距與節點列；預設 1600×1000，可用 `--width`／`--height` 驗證 iPad 與手機（1100px 以下改為頂部導覽，820px 以下節點表改為卡片）。離線情境可加 `--expect 取樣失敗 --wait 18000` 並啟動不可達節點：

```powershell
python scripts/dashboard.py --port 18643
node Testing/ui/dashboard_overview_check.js --url http://127.0.0.1:18643
node Testing/ui/dashboard_overview_check.js --url http://127.0.0.1:18643 --width 1024 --height 768 --output data/runs/ipad
node Testing/ui/dashboard_overview_check.js --url http://127.0.0.1:18643 --width 390 --height 844 --output data/runs/mobile
python scripts/dashboard.py --port 18644 --peer nobody@192.0.2.1
node Testing/ui/dashboard_overview_check.js --url http://127.0.0.1:18644 --expect 取樣失敗 --wait 18000
node Testing/ui/dashboard_tasks_check.js --url http://127.0.0.1:18643 --width 390 --height 844
```

`dashboard_tasks_check.js` 檢查任務列表、預設詳情、選取狀態、水平溢出與底部安全間距；用 `--width`／`--height` 驗證手機與 iPad。

設備維護切換用 `dashboard_maintenance_check.js`；需要一個不可達 worker 的 dashboard：

```powershell
python scripts/dashboard.py --port 18650 --peer nobody@192.0.2.1
node Testing/ui/dashboard_maintenance_check.js --url http://127.0.0.1:18650 --width 1024 --height 768
```

腳本會按「設為維護」確認卡片進入維護，再按「恢復取樣」確認回到失敗／重試狀態；證據含前後截圖，不寫入 token。測試後可刪除 `data/peer-maintenance.json`，恢復正式 runtime 狀態。

派工歷史頁用 `dashboard_history_check.js`。它用 Playwright route 注入固定 status／tasks／history，不需要真實 worker：

```powershell
python -m http.server 18645 --directory web
node Testing/ui/dashboard_history_check.js --url http://127.0.0.1:18645
node Testing/ui/dashboard_history_check.js --url http://127.0.0.1:18645 --width 390 --height 844
```

它檢查本機 macOS 歷史面板、worker 累計指標、legacy 覆蓋文字、本機與 worker 最近任務數與水平溢出；fixture 不代表真實 worker 內容。macOS 歷史來自本機 `data/runs/macos-probe`，與 worker `worker-history.ndjson` 分開。另以舊版 `features` 測資確認舊 process 顯示重啟提示，不直接顯示 HTTP 404。

LAN cookie 遺失與重新解鎖用 `dashboard_login_check.js` 驗證：

```powershell
python scripts/dashboard.py --port 18647 --host 0.0.0.0
node Testing/ui/dashboard_login_check.js --url http://<區網IP>:18647 --width 390 --height 844
```

腳本會確認未登入時出現 token 表單、登入後回首頁、cookie 為 365 天且 HttpOnly／SameSite=Lax，並用同一 storage state 開新 context 驗證不需再次登入。另會分別從 LAN 頁面與 loopback 頁面確認「最近登入」顯示成功與來源 IP，並測從外部連結開啟仍保留登入；證據不寫入 token。
