# 瀏覽器 UI 檢查

使用已安裝的 Google Chrome（`channel: chrome`，不另外下載瀏覽器）檢查設備監控頁。需要 Node.js 與 Chrome；這不是 pytest 的一部分，改動 `web/` 或 `/api/status` 後手動執行。

```powershell
npm install --prefix Testing/ui
python scripts/dashboard.py --port 18621 --peer build-arch
node Testing/ui/dashboard_sampling_check.js --url http://127.0.0.1:18621
```

檢查頁首的畫面讀取時間、頁尾取樣週期、每個 worker 的取樣狀態與版本列、本機版本列、倒數遞減，以及展開的診斷面板能否撐過 3 秒重繪。證據包含 `screenshot.png`、`observations.json` 與摘要 `README.md`，預設寫到 `data/runs/<UTC>-dashboard-ui/`，保留在本機供事後追查；需要其他位置時加 `--output`。
