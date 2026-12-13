# ChangeHistory

## 2026.12.13 Web 派工歷史與用量

**類型**: 功能 · **檔案**: `scripts/dashboard.py`、`web/index.html`、`web/app.js`、`web/js/history.js`、`web/js/api.js`、`web/js/format.js`、`web/js/types.d.ts`、`web/style.css`、`Testing/unit/test_dashboard.py`、`Testing/ui/dashboard_history_check.js`、`Testing/ui/README.md`

### 修改

- 新增 `GET /api/peers/<peer>/history?limit=N`；只接受已設定的 peer，history 結果在 dashboard 快取 60 秒。
- 新增「派工歷史」導覽：先顯示本機 `data/runs/macos-probe` 的 macOS 建構歷史，再顯示 worker 累計任務、成功／失敗／逾時、24 小時／7 天、p50／p95、輸入／產物／日誌 bytes。
- 本機 macOS 歷史與 worker history 分開標示，不把本機索引當成遠端 worker 帳本。
- 舊 dashboard process 的 `/api/status` 若沒有 `history` feature，前端只顯示本機 macOS 歷史與重啟提示，不再直接打 endpoint 而顯示 HTTP 404。
- 標示 `legacy` 與 `truncated`，並顯示保留起點；不以本機 `node` 猜測 SSH 別名。
- `get()` 現在會讀取 API JSON 錯誤訊息，history 失敗可直接顯示原因。
- 固定 fixture 的瀏覽器檢查 1200×900 與 390×844 均通過。

### 驗收

- `pytest Testing/unit/test_dashboard.py`：32 passed、9 subtests；history 端點快取、未知 peer、limit 與格式錯誤有測試。
- `dashboard_history_check.js`：fixture 下 2 個視窗均通過，無水平溢出、無 JavaScript 錯誤。
- 尚未以真實 worker 驗收：build-arch 目前是同機 macOS。

## 2026.12.13 Worker 派工歷史契約

**類型**: 功能 · **檔案**: `scripts/worker_history.py`、`scripts/openbuildnet.py`、`scripts/openbuildnet_peer.py`、`scripts/version_info.py`、`Testing/unit/test_worker_history.py`、`Docs/reference/worker-history.md`、`Docs/reference/README.md`、`Docs/development/README.md`、`TODO.md`

### 修改

- 任務完成時寫入有界 `worker-history.ndjson`；最多 1000 筆或 1 MiB，超過時保留最新並標記 `truncated`。
- 首次使用時從既有 `result.json` 回填 `legacy` 摘要，不推測缺少的耗時或輸入大小。
- 任務結果新增 `started_at`、`ended_at`、`elapsed_seconds`、`input_bytes`；歷史另記錄產物與日誌大小。
- 新增 `history` 操作：不經 Docker、不佔容量，回傳 summary、最近紀錄與 `active_task`。
- CLI：`python scripts/openbuildnet_peer.py history <peer> --limit 20`。
- `FEATURES` 增加 `history`，worker payload 納入 `worker_history.py`。

### 驗收

- `pytest Testing/unit/test_worker_history.py`：6 項通過，涵蓋回填、去重、bytes、百分位、裁切、history 操作與 limit 上限。
- `pytest Testing`：164 passed、1 skipped、45 subtests；pdoc 重新生成且 `--check` 一致。
- 尚未部署到 build-arch：`build-arch` 與 `build-macos` 是同一台機器，目前跑 macOS，沒有可用的 Arch worker；待切回 Arch 或改用另一台 Linux worker 後再驗收。

### 邊界

尚未接入 Dashboard／Web；也未擴充授權政策的 operations 枚舉。`history` 只代表 worker 保留範圍，不是所有歷史；不會保存命令、日誌或產物內容。

## 2026.12.13 macos-probe 產物保留與 V6 探針

**類型**: 功能與修正 · **檔案**: `scripts/macos_probe.py`、`examples/ipad-build-service/V6/ProbeVariant.swift`、`examples/ipad-build-service/V3/ToolchainProbe.swift`、`Testing/unit/test_macos_probe.py`、`examples/ipad-build-service/README.md`、`data/README.md`

### 修改

- `macos_probe.py` 建構前後清理最舊的 `data/runs/macos-probe/<32 位 task ID>/`；預設保留 30 個任務、總量 1 GiB，可用環境變數調整。
- Mac 遠端 `~/OpenBuildNet/macos-probe/` 建構前後也清理，預設保留最新 5 個任務；`--reuse-library` 指定的任務不刪。
- 只處理 32 位十六進位 task ID；目前任務、近六小時內仍在執行的任務與非任務目錄不刪除。
- 新增 V6 只讀 SDK／工具鏈探測；報告列出候選路徑、可讀 SDK／toolchain／compiler 與環境，路徑以 `<APP_CONTAINER>`／`<APP_BUNDLE>` 遮蔽。
- V6 找不到 SDK 或編譯器時標記限制，不宣告本地編譯能力；實機 `928F7214-...` 確認 sandbox 無可讀 Apple SDK／toolchain／compiler。
- 新增 [Apple 授權與 V6 結論](UseCases/04-development-services.md#2026-12-13-v6-sdk-探測結果與-apple-限制)；V6B 本地 Apple 編譯暫停。

### 驗收

- `pytest Testing/unit/test_macos_probe.py`：7 項通過，涵蓋數量上限、bytes 上限、目前任務保護、非任務目錄、執行中與過期殘留。
- V6 Mac 建構任務 `a282c71be84245b8ae4996aa61d6c9fb` 使用 redaction 修正後成功建構，IPA SHA-256 `65fb88b4c2b6ddac020677af7baba609bf8f7bd6e8f528adec2e739eb8c98609`；待 iPad 重新側載取得遮蔽後報告。
- 舊報告 `70b976...` 與使用者提供的 `928F...` 仍含 bundle／toolchain container UUID，不能直接提交。

### 邊界

保留政策只管理 `data/runs/macos-probe`，不影響其他 `data/runs` 批次或 iPad 預覽收據。刪除是永久移除，不會放入回收站；需要長期保存的 IPA 應先複製到其他位置。

## 2026.12.9 Web 維護切換

**類型**: 功能 · **檔案**: `scripts/dashboard.py`、`web/js/api.js`、`web/js/nodes.js`、`web/style.css`、`config/dashboard.toml`、`Testing/unit/test_dashboard.py`、`Testing/ui/dashboard_maintenance_check.js`、`Testing/ui/README.md`、`Docs/Development.md`、`data/README.md`、`.gitignore`、`TODO.md`

### 修改

- 設備卡新增「設為維護／恢復取樣」；已授權 LAN／iPad 可直接操作，不需要 SSH。
- 新增 `POST /api/maintenance`：只接受已授權來源、JSON 與 Host／Origin 檢查；只允許設定中的 peer。
- Web 切換寫入 `data/peer-maintenance.json` runtime override，立即更新 `Monitor`，重啟後仍保留；`config/dashboard.toml` 的 `[maintenance]` 作為預設。
- 切換成功與失敗寫入 `dashboard-audit-<port>.ndjson`。
- 恢復取樣後回到正常排程；維護狀態保留最後有效資料並清除失敗計數。

### 驗收

- 1024×768 headless Chrome：設為維護 → 卡片顯示「維護中（暫停取樣）」與「恢復取樣」；恢復 → 回到等待／失敗狀態；9/9 通過，無 JavaScript 錯誤。
- API 測試涵蓋持久化、merge、LAN 授權、Origin 拒絕、未知 peer 與過期時間。
- 證據：`data/runs/20261209T034815Z-maintenance-control/`。
- `pytest Testing`：130 passed、1 skipped（新增 3 項維護 API 測試）。

### 邊界

Web 按鈕目前只切換無期限維護；需要到期時間時仍寫 `config/dashboard.toml`。維護只影響 dashboard 探測與呈現，不會改變 worker 的接單政策，也不會在 worker 上建立狀態。

## 2026.12.9 取樣退避與維護狀態

**類型**: 修正 · **檔案**: `scripts/dashboard.py`、`scripts/nodes_config.py`、`config/dashboard.toml`、`web/js/nodes.js`、`web/js/overview.js`、`web/js/types.d.ts`、`Testing/unit/test_dashboard.py`、`Testing/unit/test_nodes_config.py`、`Docs/Development.md`、`TODO.md`

### 原因

worker 探測固定每 15 秒一次。build-arch 從 12/8 23:58 起失聯，到了 12/9 11:28 已累積 2711 次失敗，約等於 11.3 小時；這不是瞬斷，而是機器被移作他用後仍以固定頻率重試。固定輪詢會讓失敗次數、日誌與 SSH 嘗試失去意義，也無法區分「意外失聯」與「刻意維護」。

### 修改

- 連續失敗改為指數退避：30、60、120、240 秒，上限 300 秒；成功後回到 15 秒。`next_check_at` 反映真正的下次重試。
- 失敗原因改為可操作的分類；不再只顯示 `CalledProcessError`，會區分 SSH 逾時、exit code、本機執行失敗與回覆格式錯誤。
- `config/dashboard.toml` 新增 `[maintenance]`：值為 `true`（無期限）或帶時區的 ISO 8601 到期時間；維護中的節點不啟動 SSH、不計失敗、保留最後有效讀值，到期後自動恢復探測。
- 設備卡片顯示「維護中（暫停取樣）」與維護期限；全局總覽新增「維護」計數，維護中的節點不再計為異常。
- 全局總覽的執行中任務只計入線上節點；非線上或維護節點的舊任務標示「最後讀值」，避免把舊狀態當成現在。

### 驗收

- 18648（不可達節點）：第一次失敗 `failures=1`，6 秒後仍為 1，下次重試約 30 秒後；未再每 15 秒探測。
- 18649（同一節點設為維護）：`state=maintenance`、`failures=0`、`next_check_at=null`、`error=null`，不啟動 SSH。
- 全局總覽 UI：摘要顯示「維護 1」，節點列顯示「維護中」，無水平溢出、無 JavaScript 錯誤。
- 證據：`data/runs/20261209T033400Z-backoff-maintenance/`。
- `pytest Testing`：127 passed、1 skipped（新增 4 項退避／維護測試）。

### 邊界

維護設定在 dashboard 啟動時載入；修改 `[maintenance]` 後需重啟 dashboard。維護狀態不寫入任務結果，也不會自動改變 worker 的接單政策；它只控制 dashboard 是否探測，以及如何呈現。

## 2026.12.6 Dashboard 啟動模式收斂到 config

**類型**: 修正 · **檔案**: `config/dashboard.toml`、`scripts/nodes_config.py`、`scripts/dashboard.py`、`scripts/restart_dashboard.py`、`.vscode/tasks.json`、`.vscode/launch.json`、`Testing/unit/test_nodes_config.py`、`Testing/unit/test_restart_dashboard.py`、`Docs/Development.md`、`TODO.md`

### 原因

LAN 偏好只存在 `Start dashboard (LAN)` task 的 `--host`；一般的 Start 用 loopback，Restart 只沿用舊 process 的 host。舊 process 不存在時，純 Restart 會回到 loopback；如果舊 process 是 loopback，重啟也不會變 LAN。Start 與 Restart 因而像兩個不同模式。

### 修改

- `config/dashboard.toml` 新增 `host = "0.0.0.0"`；程式預設仍是 loopback，沒有 `host` 設定時不主動對外。
- `dashboard.py` 省略 `--host` 時讀設定檔；`--host` 明確指定時覆寫。啟動輸出顯示實際綁定位址與來源。
- `restart_dashboard.py` 的 host 優先序：明確 `--host` → 設定檔 `host` → 舊 process 的 host → loopback。沒有舊 process 時仍依設定檔開 LAN。
- 移除重複的 **Start dashboard (LAN)** task；Start／Restart 共用同一份 host／peers。
- **Dashboard（僅本機）** 明確加 `--host 127.0.0.1`；**Dashboard（config/dashboard.toml）** 依設定啟動。

### 驗收

- `python scripts/dashboard.py --port 18647`（不帶 host）輸出 `綁定：0.0.0.0（config/dashboard.toml）`，`/api/status` 回 `host=192.168.0.102`、`lan=true`。
- 無執行中 process 時 `restart_dashboard.restart(18647)` 回 `host: 0.0.0.0`，不再落到 loopback。
- 測試涵蓋 config host、CLI 覆寫、無 process 重啟與非法 host。
- 證據：`data/runs/20261206T074951Z-dashboard-host-config/`。
- `pytest Testing`：123 passed、1 skipped。

## 2026.12.6 Dashboard 安全事件紀錄

**類型**: 功能 · **檔案**: `scripts/dashboard.py`、`web/js/nodes.js`、`web/js/types.d.ts`、`web/style.css`、`Testing/unit/test_dashboard.py`、`Testing/ui/dashboard_login_check.js`、`Docs/Development.md`、`data/README.md`、`.gitignore`、`TODO.md`

### 修改

- 新增 `AuditLog`：JSONL 安全事件寫入 `data/logs/dashboard-audit-<port>.ndjson`；單檔 1 MiB，保留 `.1`–`.5`，各 dashboard 實例分開。
- 只記錄登入成功／失敗、未授權 API、Host／Origin 拒絕與 token 輪替；欄位含 UTC 時間、結果、來源 IP、截斷的 User-Agent。**不記 token、cookie、Authorization、query string 或 request body。**
- `/api/status` 對所有已授權來源回傳最近 5 次登入；含 token 的 LAN 網址與 token 管理狀態仍只回 loopback。已授權的 LAN 用戶可從平板看到登入失敗與來源 IP，不必回主機查看。
- 設備監控的本機卡片顯示最近登入（時間、成功／失敗、來源 IP）；LAN 頁面也可見。
- 寫入失敗只印 stderr，不讓稽核日誌故障中斷請求。

### 驗收

- 單元測試涵蓋輪替、只取登入事件、query 去識別、handler 來源位址、LAN 與 loopback 都取得最近登入。
- 瀏覽器（1024×768、390×844）確認登入後本機頁面顯示 `成功 · 192.168.0.102`；截圖中的 LAN token 已遮蔽。
- 日誌不含 token；證據：`data/runs/20261206T073801Z-lan-recent-lax/`。
- `pytest Testing`：119 passed、1 skipped（新增 3 項）。

### 邊界

目前只記安全事件，不是完整 HTTP access log；影片或一般頁面讀取不逐筆記錄。保留量以大小為準（約 6 MiB），沒有日期保留政策。

## 2026.12.6 LAN 解鎖：持久 cookie 與登入頁

**類型**: 修正 · **檔案**: `scripts/dashboard.py`、`web/login.html`、`web/js/api.js`、`web/js/nodes.js`、`Testing/unit/test_dashboard.py`、`Testing/unit/test_web_readability.py`、`Testing/ui/dashboard_login_check.js`、`Docs/Development.md`、`data/README.md`、`TODO.md`

### 原因

`data/dashboard-token` 沒有變、dashboard 重啟也沿用同一組 token，但原本的 `obn_token` 是 **session cookie**（沒有 `Max-Age`）。瀏覽器或 iPad 重開、關閉分頁或清除網站資料後 cookie 消失；接著 `/` 只回一段 401 文字，沒有重新輸入 token 的入口，因此看起來像 token 突然失效。

### 修改

- LAN cookie 改為持久 cookie：`Max-Age=31536000`（365 天）、`HttpOnly`、`SameSite=Lax`、`Path=/`；token 本身仍由 `data/dashboard-token` 保存，不在時間到後自動更換。Lax 讓從其他 App／書籤開啟的頂層導覽仍會帶 cookie。另有 `Expires` 與 `Priority=High`，且每次開首頁會刷新 cookie 期限。
- 登入成功後導向 `/?login=1`；若瀏覽器沒有保留 cookie，解鎖頁會明確提示檢查網站資料／無痕模式，不再無聲地回到登入畫面。
- `/favicon.ico` 回 204 且不記成未授權事件，避免瀏覽器自動請求污染安全日誌。
- `/` 在 cookie 無效時顯示解鎖頁（200），不再只回 401 文字；新增 `/login` 表單與 `POST /login`，驗證成功後設定持久 cookie 並 303 回 `/`。
- 帶 `?token=` 的網址仍可直接換 cookie，並延長為一年；token 輪替也使用同一個 cookie 設定。
- `/api/status` 等 API 未授權仍回 401；前端 `api.js` 遇到 401 會導向 `/login`。
- LAN 存取面板增加 `/login` 提示，讓 cookie 遺失時知道從哪裡重新解鎖。
- 解鎖頁只使用 inline CSS，CSP 不載入外部資源；登入 POST 保留 Host／Origin 檢查，僅 `/login` 接受瀏覽器在錯誤文件上的 `Origin: null`。
- 文件補上 CLI 等價輪替方式：主機 loopback 呼叫 `POST /api/token/rotate`；直接刪除 token 檔不會立即讓執行中的服務換 token。

### 驗收

- `test_dashboard.py`：22 passed、9 subtests；涵蓋登入頁、`POST /login`、持久 cookie、錯誤 token、輪替後舊 cookie。
- 瀏覽器（1024×768、390×844）：未登入顯示表單、登入後回首頁、cookie 365 天且 HttpOnly／SameSite=Lax、以同一 cookie 的新 context 不需再登入。
- 證據：`data/runs/20261205T234104Z-lan-login/`、`data/runs/20261205T234126Z-lan-login-mobile/`。

### 邊界

無痕模式、手動清除網站資料或重新產生 token 仍會使舊 cookie 失效，需重新輸入 token；這不是裝置配對或簽發系統。token 仍不可外流。

## 2026.12.4 Web 版面安全間距與響應式

**類型**: 介面 · **檔案**: `web/style.css`、`web/index.html`、`web/js/overview.js`、`Testing/ui/dashboard_overview_check.js`、`Testing/ui/dashboard_tasks_check.js`、`Testing/ui/README.md`、`Docs/development/web-maintainability.md`、`TODO.md`、`data/README.md`

### 修改

- 頁面左右留白改為 `clamp(22px, 2.6vw, 48px)`；`main` 與側欄底部保留 72px 安全間距，頁尾不再緊貼 Windows 工作列或平板手勢區。
- 1500px 以上全局總覽將節點表與最近結果左右並排；較窄時上下堆疊，減少向下捲動。
- 1100px 以下側欄改頂部導覽；820px 以下節點表改為帶 `data-label` 的卡片；650px 以下摘要改兩欄。
- 900px 以下任務統計改兩欄、設備卡改單欄、任務列表上限 360px；650px 以下任務列表 300px、篩選輸入全寬、節點卡內距 18px。
- 表頭保留給輔助技術，不以 `display:none` 移除；卡片欄位標籤只在窄版顯示。
- 新增 `dashboard_tasks_check.js`，驗證任務列表、預設詳情、水平溢出與底部安全間距；設備監控檢查支援 `--width`／`--height`。

### 驗收

- 全局總覽五種視窗全數通過：1600×1000、1920×1080、1024×768、768×1024、390×844；均無水平溢出、底部 72px、無 JavaScript 錯誤。
- 768 與 390 使用卡片表格；1024 與桌面使用表格；1100 以下為頂部導覽。
- 任務與成果：1920、1024、768、390 全數通過；手機統計兩欄、列表上限 300、篩選全寬。
- 設備監控：1920、1024、768、390 全數通過；768 與 390 為單欄卡片。
- 證據：`data/runs/20261204T070134Z-responsive-layout/`、`data/runs/20261204T074744Z-pages-responsive/`。

## 2026.12.4 固定前端 TypeDoc 版本與移除來源連結

**類型**: 修正 · **檔案**: `typedoc.json`、`scripts/render_web_reference.mjs`、`Docs/reference/README.md`、`Docs/reference/web/**`、`Docs/ChangeHistory.md`

### 修改

- 確認根因是 `npm audit fix --force`：它為了 minimatch advisory 把 TypeDoc 從 0.28.20 降級到 0.23.25，並改寫 `package.json`／lock；0.23 沒有 `Application.bootstrapWithPlugins`，才出現 TypeError。
- 還原為 TypeDoc 0.28.20 並以 `npm ci` 重新安裝。TypeDoc 0.28.20 已是 npm 最新版；該 minimatch advisory 沒有不降級的自動修正，屬開發期文件工具風險，不能套用 `--force`。
- 新增 `preinstall` 檢查：package.json 或 lock 不是 0.28.20 時拒絕安裝，並提示先還原兩個檔案再 `npm ci`。
- 生成腳本加入版本守衛：TypeDoc 不是 0.28.20 或缺少 API 時，直接提示執行 `npm ci`，不再只拋出 `bootstrapWithPlugins is not a function`。
- TypeDoc 設定 `disableSources: true`；預設會把目前 HEAD 的 GitHub blob 連結寫進每個頁面，導致每次提交後生成文件漂移。移除後文件與 commit 無關。

### 驗收

- `npm ci` 後 TypeDoc 0.28.20；`node scripts/render_web_reference.mjs` 可正常生成。
- `node scripts/render_web_reference.mjs --check` 一致，頁面不再包含 `Defined in` 或 GitHub blob commit 連結。
- `pytest Testing`：全套測試通過。

## 2026.12.4 前端模組參考：JSDoc + TypeDoc

**類型**: 文件 · **檔案**: `web/js/*.js`、`web/js/types.d.ts`、`typedoc.json`、`jsconfig.json`、`package.json`、`package-lock.json`、`scripts/render_web_reference.mjs`、`Docs/reference/web/**`、`Testing/unit/test_web_reference_docs.py`、`.vscode/tasks.json`、`.gitattributes`、`Docs/reference/README.md`、`Docs/development/web-maintainability.md`、`TODO.md`

### 修改

- 為 `web/js` 的公開函式、狀態與常數補 JSDoc；新增 `types.d.ts` 描述 worker 版本、任務、peer、status 與 dashboard process 的資料形狀。
- 以 TypeDoc 0.28.20（TypeScript 6）生成 `Docs/reference/web`；根目錄 `package.json` 固定版本，`node_modules` 不進 Git。
- 新增 `scripts/render_web_reference.mjs` 生成與 `--check` 漂移比對；`test_web_reference_docs.py` 在已安裝 TypeDoc 時執行檢查，未安裝時跳過。
- VS Code 新增 **OpenBuildNet: Build Web reference**；`Testing/ui` 的 Node 測試工具不納入前端 API 參考。
- `Docs/reference/web` 在 `.gitattributes` 標為 generated 並停用 diff。

### 驗收

- TypeDoc 生成 56 個檔案，`node scripts/render_web_reference.mjs --check` 一致。
- 產生頁面含公開函式、參數型別、`WorkerVersion`、`TaskSummary`、`StatusSnapshot` 等介面與欄位。
- 無機器絕對路徑；`web/js` 行長護欄仍通過。
- `pytest Testing`：115 passed、1 skipped、45 subtests（TypeDoc 檢查已執行）。

## 2026.12.4 全局 Web 總覽

**類型**: 功能 · **檔案**: `web/app.js`、`web/index.html`、`web/style.css`、`web/js/overview.js`、`Testing/ui/dashboard_overview_check.js`、`Testing/ui/README.md`、`Docs/development/web-maintainability.md`、`TODO.md`、`data/README.md`

### 修改

- 新增「全局總覽」視圖：摘要節點／正常／異常／等待／可接單／執行中／本機任務數量。
- 節點表格顯示狀態、最後回報、名額／接單、執行中任務與版本；失敗節點保留最後有效讀值，不隱藏。
- 最近結果只取本機已索引任務，顯示最近 5 筆與總數，並標出節點、時間與任務 ID；不假裝有遠端歷史。
- `refreshStatus` 每 3 秒同步總覽；導覽新增全局視圖，維持唯讀。
- 新增 `dashboard_overview_check.js`，涵蓋正常與不可達節點兩種情境。

### 驗收

- 正常節點：7/7 通過（表格六欄、最近結果 5/35、無 JavaScript 錯誤）。
- 不可達節點：8/8 通過，顯示「取樣失敗（連續 N 次）」，摘要異常 1，最近本機結果仍可讀。
- 既有設備監控取樣回歸：13/13。
- 證據：`data/runs/20261204T063111Z-global-overview/`。

## 2026.12.4 Manifest 簽章與信任根

**類型**: 安全 · **檔案**: `scripts/release_manifest.py`、`scripts/deploy_worker.py`、`schemas/release-manifest.schema.json`、`Testing/unit/test_release_manifest.py`、`Testing/unit/test_deploy_worker.py`、`config/release-public-key.pem`、`.gitignore`、`Docs/WindowsArchSSH.md`

### 修改

- manifest 新增 Ed25519 簽章物件：`algorithm`、`key_id` 與 base64 `value`；簽章涵蓋排除 `signature` 後的 canonical manifest。
- 新增 `generate_keypair`、`sign_manifest`、`verify_manifest`；使用系統 OpenSSL，不新增 Python 加密依賴。
- 私鑰固定放 `data/release-signing-key.pem`（Git 忽略），公鑰放 `config/release-public-key.pem`（進版控，作為信任根）。
- 封裝時簽章並以本機公鑰立即驗證，產生 `manifest.canonical.json` 與 `manifest.signature.bin`。
- 部署拒絕未簽章 manifest；上傳 canonical、簽章與公鑰後，worker 先驗簽再驗 archive，第一次成功後才把公鑰寫入 `trust/release-public-key.pem`。
- `release-manifest.schema.json` 的 `signature` 由保留欄位改為固定物件格式。

### 驗收

- `pytest Testing`：114 passed、1 skipped、45 subtests。
- 真實專案金鑰封裝、簽章與本機驗證通過。
- 實機：部署前 content `b547e969b17d` 與 worker `ea2dbce52831` 不同，FAIL；部署 signed release `48f0f8f82e6d-b547e969b17d` 後 OK。首次部署 trust 檔不存在，驗簽成功後才寫入；worker 公鑰 SHA-256 `30759177dba9943f…` 與本機 `config/release-public-key.pem` 一致。
- 遠端 `releases/current/manifest.json` 含 Ed25519 簽章；本機 canonical 驗簽通過。evidence: `data/runs/20261204T061700Z-manifest-signature/`。

## 2026.12.4 版本比對精度：以 worker 內容雜湊判定

**類型**: 修正 · **檔案**: `scripts/version_info.py`、`scripts/deploy_worker.py`、`scripts/release_manifest.py`、`scripts/openbuildnet_peer.py`、`web/js/format.js`、`web/js/nodes.js`、`Testing/unit/test_version_info.py`、`Testing/unit/test_release_manifest.py`、`Testing/unit/test_deploy_worker.py`、`Docs/WindowsArchSSH.md`

### 修改

- `version_info` 集中定義 `WORKER_FILES` 與 `source_digest`；本機 git 版本也計算 `content_sha256`，與打包使用的集合完全一致。
- `deploy_worker` 共用 `WORKER_FILES`，封裝雜湊改用本機已算好的內容雜湊。
- `release_manifest.is_same_release` 優先比較 `content_sha256`；文件、Web 或本機 dashboard 提交只改變 `release_id` 時不再重裝 worker。
- `version_status` 先比內容雜湊：內容相同即使 commit 不同也算一致；內容不同、worker 自身 dirty 或協定不同仍失敗。舊 worker 沒有內容雜湊時退回 release／commit 比對。
- Web 設備卡片以內容雜湊判定；相同時顯示 muted 說明，不再誤報 worker 落後；不同時顯示兩邊內容前 12 碼。

### 驗收

- 單元測試涵蓋本機／打包雜湊一致、同內容不同 commit、內容不同、非 worker dirty、worker dirty、部署略過與 manifest 內容判定。
- `pytest Testing`：110 passed、1 skipped、45 subtests。
- API 參考重新生成並通過 `--check`。
- 實機：部署前 FAIL（本機內容 `ea2dbce52831`、worker `53b8c9f06311`）；部署 release `594c950de141-ea2dbce52831` 後 OK，兩邊內容一致。
- 文件-only 提交後 `status` 仍 OK，`deploy --all` 因內容相同略過；UI 顯示 muted 的內容一致說明，不再誤報落後。證據：`data/runs/20261204T045021Z-version-content/`。

## 2026.12.4 Web 前端 Phase 2：ES modules 拆分

**類型**: 重構 · **檔案**: `web/app.js`、`web/js/*.js`、`web/index.html`、`scripts/dashboard.py`、`Testing/unit/test_web_readability.py`、`Testing/unit/test_dashboard.py`、`Docs/development/web-maintainability.md`、`TODO.md`、`data/README.md`

### 修改

- `app.js` 只保留摘要、輪詢、導覽與事件綁定；`api`、`dom`、`format`、`state`、`tasks`、`nodes` 拆成原生 ES modules。
- `nodes.js` 再拆成 `renderLocalCard`、`renderLanAccess`、`renderWorkerCard`、`renderCompatibility`、`renderWorkerRuntime`、`renderWorkerResources`、`renderWorkerRaw`。
- dashboard 新增 `/js/*.js` 靜態路由；檔名限制字元、拒絕路徑跳脫，並對 `.js` 明確回傳 JavaScript MIME。路由沿用原本的 Host 與 token 檢查。
- 測試新增：HTML 必須以 `type="module"` 載入入口、相對 import 必須存在、模組 MIME、路徑跳脫與 LAN token 邊界。

### 驗收

- `pytest Testing`：104 passed、1 skipped、45 subtests。
- API 參考重新生成，`render_reference_docs.py --check` 一致。
- UI：取樣 13/13、LAN 8/8、任務與成果 35 筆且無 JavaScript 錯誤；證據在 `data/runs/20261204T043325Z-web-modules/`。
- 18620 的舊 dashboard process 沒有 `/js/*` 路由；重啟後才會載入新前端。

## 2026.12.4 Web 前端 Phase 1：格式化與可讀性護欄

**類型**: 重構 · **檔案**: `web/app.js`、`web/index.html`、`web/style.css`、`Testing/unit/test_web_readability.py`、`Docs/development/web-maintainability.md`、`TODO.md`

### 修改

- 以 Prettier 3.10.2 純格式化 HTML／CSS／app.js，未改畫面或行為。
- 新增靜態護欄：web 原始碼單行上限 200 字元，且不得使用 `innerHTML`；未來 `web/js/*.js` 自動納入。
- 盤點文件補上 Phase 1 前後的行長、行數與後續 Phase 2 範圍。

### 驗收

- 格式化後 `app.js` 493 行（最長 197）、`index.html` 77 行（最長 84）、`style.css` 562 行（最長 69）；三者都沒有超過 200 字元。
- UI 取樣檢查 13/13、LAN 檢查 8/8；截圖與 observations 在 `data/runs/20261204T004532Z-web-readability/`。
- `pytest Testing`：100 passed、1 skipped，含新的可讀性測試。

## 2026.12.4 協定版本與能力可見性

**類型**: 功能 · **檔案**: `scripts/openbuildnet_peer.py`、`scripts/dashboard.py`、`web/app.js`、`Testing/unit/test_diagnostics_contract.py`、`Testing/unit/test_version_info.py`、`Testing/unit/test_dashboard.py`、`Testing/ui/dashboard_sampling_check.js`、`Docs/Development.md`、`Docs/WindowsArchSSH.md`、`TODO.md`

### 修改

- `capabilities`／`diagnostics` 在 `worker_version` 之外，新增 top-level `protocol_version` 與 `features`。
- `version_status` 對「worker 未回報協定」直接視為不一致並提示更新，不再只在兩邊都有值時才比對。
- dashboard 的 `server` 快照加入支援的協定與 features；本機卡片顯示協定，worker 卡片在協定缺失或不同時顯示 callout。
- UI 檢查新增本機與 worker 協定列。

### 驗收

- 單元測試涵蓋缺協定、協定不同、top-level 契約與 dashboard server 欄位；全套 98 passed、1 skipped。
- 實機 build-arch：部署 release `c987fa38655e-53b8c9f06311` 後 `status --all` OK；`capabilities` 回報 top-level protocol 1 與 4 項 features；UI 檢查 13/13，本機與 worker 卡片都顯示協定 1。
- 證據：`data/runs/20261204T003453Z-protocol/`。

## 2026.12.4 監控取樣並行化

**類型**: 修正 · **檔案**: `scripts/dashboard.py`、`Testing/unit/test_dashboard.py`、`Docs/Development.md`、`TODO.md`

### 修改

- `Monitor.submit_checks` 為每個到期 peer 啟動獨立 daemon 檢查；`active` 集合避免同一節點重疊檢查。
- 慢節點或 SSH 逾時只影響自己的卡片，不再阻塞其他 peer 的 15 秒取樣；checking／next_check_at／連續失敗次數照常保留。
- 新增慢／快 peer 測試，確認快節點先完成且不會重複啟動。

### 驗收

- `test_dashboard.py` 19 passed；全套 97 passed、1 skipped。
- 實機 18635：設定依序為 `nobody@192.0.2.1`（不可達）與 `build-arch`。2 秒時不可達節點仍在 checking，`build-arch` 已 online 且有 last_success；8 秒時不可達節點 unknown（failures=1），`build-arch` 仍 online。證明第一個慢節點不阻塞後面的節點。
- 證據：`data/runs/20261204T002224Z-monitor-concurrency/`。

## 2026.12.4 批次節點狀態與部署

**類型**: 功能 · **檔案**: `scripts/nodes_config.py`、`scripts/openbuildnet_peer.py`、`scripts/deploy_worker.py`、`scripts/dashboard.py`、`Testing/unit/test_status_batch.py`、`Testing/unit/test_nodes_config.py`、`Testing/unit/test_deploy_worker.py`、`Docs/Development.md`、`Docs/WindowsArchSSH.md`、`TODO.md`

### 修改

- 抽出 `nodes_config.py`，dashboard、批次 status 與 deploy 共用 `config/dashboard.toml` 的節點解析與別名驗證。
- `openbuildnet_peer.py status --all` 逐節點查詢版本，單一節點失敗不中止；支援 `--json` 與批次退出碼。
- `deploy_worker.py deploy --all` 只封裝一次，逐節點部署；已是同一 release 的節點略過；單一節點失敗不中止其他節點，批次結果明確列出。
- `rollback --all` 逐節點回滾；同樣保留其他節點結果。
- 批次命令支援 `--config`；deploy 保留 `--force` 與 `--allow-dirty`。

### 驗收

- 單元測試涵蓋多節點成功、單節點失敗隔離、dirty 中止、批次回滾與設定解析；全套 96 passed、1 skipped。
- 實機 build-arch：部署前 `status --all` 為 FAIL（本機 a723e43、worker bbd7813，退出碼 1）；`deploy --all` 部署 release `a723e43feb88-159ee0dbac3b` 成功；部署後 status OK、第二次 deploy 略過；worker 的 version.json、manifest 與 nodes_config 均存在。
- 證據：`data/runs/20261203T234437Z-batch-operations/`。

## 2026.12.4 本地時間標示

**類型**: UI／文件 · **檔案**: `web/index.html`、`web/app.js`、`scripts/deploy_worker.py`、`Testing/ui/dashboard_sampling_check.js`、`Testing/unit/test_deploy_worker.py`、`Docs/Development.md`、`Docs/WindowsArchSSH.md`、`data/README.md`

### 修改

- 目錄名與 manifest 保持 UTC（`Z`／`+00:00`）；dashboard 頁尾顯示「畫面時間：本地 UTC±HH:MM」，`deploy` 印出本地封裝時間並標示目錄名使用 UTC。
- 文件說明 Windows 檔案總管的修改時間是本地時間，與 UTC 目錄名可能相差一天；排序與追溯以 UTC 名稱和 manifest 為準。
- UI 檢查新增時區標示項目；`versionNote` 顯示 release_id 與協定。

### 驗收

- UI 檢查 11 項通過：`data/runs/20261203T233713Z-dashboard-ui/`（頁尾 `本地 UTC+08:00`）。
- `test_local_time_includes_offset` 通過；全套 86 passed、1 skipped。

## 2026.12.4 版本包 manifest 與內容識別

**類型**: 功能 · **檔案**: `schemas/release-manifest.schema.json`、`scripts/release_manifest.py`、`scripts/version_info.py`、`scripts/deploy_worker.py`、`scripts/openbuildnet_peer.py`、`web/app.js`、`Testing/unit/test_release_manifest.py`、`Testing/unit/test_deploy_worker.py`、`Testing/unit/test_version_info.py`、`Docs/WindowsArchSSH.md`、`TODO.md`

### 修改

- 新增 `release-manifest.schema.json` 與 `release_manifest.py`：`release_id` 由 commit 前 12 碼與內容 SHA-256 前 12 碼組成，記錄 archive 雜湊／大小、worker protocol／features、最低 bootstrap／dashboard、channel、撤回／過期與保留的 signature 欄位。
- `version.json` 寫入 `release_id`、`content_sha256`、`protocol_version`、`features`；`capabilities`／`diagnostics` 透過 `worker_version` 回報。
- `deploy_worker.py` 封裝時產生 `manifest.json`；部署前若 worker 已是同一 `release_id` 直接略過（`--force` 可重裝）；遠端先驗 archive SHA-256、version.json release_id，切換後再核對 capabilities 的 release_id 與 protocol，失敗回滾。
- `status` 與設備監控顯示 release_id／協定；舊 bundle 缺欄位時明確顯示未知。
- signature 欄位保留但尚未實作；目前只走 SSH 推送，中央拉取前必須補簽章與信任根。

### 驗收

- `pytest Testing/unit`：81 passed、1 skipped；全套 85 passed、1 skipped。
- 實機封裝（dirty 工作樹，僅驗證結構）：release_id `77e2242d8314-1edb9f046dd8`、archive SHA-256 `0fa1b47f...59b63ed`、protocol 1、features 4 項；`version.json` 與 manifest 一致。
- 實機部署 build-arch：首次成功安裝 release `bbd78136c081-1edb9f046dd8`（protocol 1，archive SHA-256 `03fc62db...263589`）；第二次略過；`--force` 重裝成功。`status` 回報版本一致，worker 的 `version.json` 含 release／協定欄位，`manifest.json` 與本機封裝雜湊相同。
- 證據：`data/runs/20261203T233439Z-release-manifest/`。

## 2026.12.4 節點清單改由 config/dashboard.toml 讀取

**類型**: 功能 · **檔案**: `config/dashboard.toml`、`scripts/dashboard.py`、`scripts/restart_dashboard.py`、`.vscode/launch.json`、`web/app.js`、`Testing/unit/test_dashboard.py`、`Testing/unit/test_restart_dashboard.py`、`Docs/Development.md`、`Testing/ui/README.md`

### 修改

- 新增 `config/dashboard.toml`（`peers = ["build-arch"]`）；dashboard 預設讀取，不再要求啟動時傳 `--peer`。
- `--peer` 明確指定時覆寫設定；`--no-peers` 只顯示本機；`--config` 可換檔案。設定檔缺漏或 `peers = []` 時只顯示本機。
- 重啟沿用 `--host`／`--config`／`--token` 與 `--no-peers` 模式，但**不沿用舊 process 的 `--peer`**；節點由設定檔重讀。臨時別名要跨重啟存活就寫進設定檔。
- VS Code：預設 Dashboard 讀設定；「僅本機」用 `--no-peers`；LAN 啟動不傳 `--peer`。未設定節點的提示改指向設定檔。

### 驗收

- 單元測試：`test_dashboard.py` 18 passed、`test_restart_dashboard.py` 7 passed；全套 75 passed、1 skipped。
- 實機 18631：cmdline 無 `--peer`，啟動讀到 `build-arch`；restart 後 cmdline 仍無 `--peer`，`/api/status` 仍有 `build-arch`。
- 實機 18632：`--no-peers` 啟動 0 個 peer；restart 保留 `--no-peers`，peer 數仍為 0。
- UI 檢查 10 項通過：以設定檔啟動（未傳 `--peer`）仍顯示 `build-arch` 卡片；證據 `data/runs/20261203T215320Z-dashboard-ui/`。

## 2026.12.4 監看快照寫入失敗不終止監看

**類型**: 修正 · **檔案**: `scripts/openbuildnet_peer.py`、`Testing/unit/test_peer_resources.py`

### 修改

- `_monitor_resources.record` 在原子發布快照遇到 `OSError`（Windows 讀取端暫時鎖住檔案）時記錄 `publish_error`，下一輪繼續嘗試，不再讓整個資源監看停止。
- 新增測試：第二次寫入注入 `PermissionError`，確認後續仍會發布讀值並留下快照。

### 驗收

- 資源監看測試 10 passed、1 skipped；壓力測試 50 次 0 失敗。
- 全套連續兩次 70 passed、1 skipped。

## 2026.12.4 LAN 首次連線面板與 token 輪替

**類型**: 功能 · **檔案**: `scripts/dashboard.py`、`web/app.js`、`web/style.css`、`Testing/unit/test_dashboard.py`、`Testing/ui/dashboard_lan_check.js`、`Testing/ui/README.md`、`Docs/Development.md`、`data/README.md`

### 修改

- `/api/status` 只對 loopback 回傳含 token 的 `lan_url` 與 `token_managed`；LAN 來源一律取得 `null`／`false`，平板不需要也不可能從狀態 API 取得密鑰。
- 「設備監控 → 本機設備」新增 **LAN 存取** 面板：完整網址、複製按鈕與「重新產生 token」；網址輸入框佔滿整列，按鈕置於下一列。
- `POST /api/token/rotate` 只接受已授權來源；原子替換 `data/dashboard-token` 後才切換記憶體中的值，舊 cookie 立即失效，呼叫端取得新 cookie 與新網址。寫檔失敗回 500 並保留舊 token。
- 只有 dashboard 管理的檔案 token 可輪替；以 `--token`／環境變數提供時回 409，頁面不顯示按鈕。
- 新增 `Testing/ui/dashboard_lan_check.js`：主機頁面顯示網址與按鈕、輪替後更新、平板頁面不再看到網址；輪替請求由瀏覽器攔截，不動實際 token，證據中的 token 已遮蔽。

### 驗收

- `pytest Testing/unit/test_dashboard.py`：15 passed（含輪替、寫檔失敗、409、狀態 API 只回 loopback）；全套 70 passed、1 skipped。
- 實機 18630（`--host 0.0.0.0`）：loopback 取得 `lan_url`；LAN 無 token 回 401、帶 cookie 取得 `lan_url: null`。
- UI 檢查 8 項通過：`data/runs/20261203T212913Z-dashboard-lan/`（主機頁面與平板頁面截圖）。

## 2026.12.4 LAN token 自動產生並保存

**類型**: 功能 · **檔案**: `scripts/dashboard.py`、`data/README.md`、`.gitignore`、`Docs/Development.md`、`Testing/unit/test_dashboard.py`

### 修改

- LAN 模式未提供 `--token`／`OPENBUILDNET_DASHBOARD_TOKEN` 時，自動產生 token 並寫入 `data/dashboard-token`（Git 忽略；POSIX 0600），後續啟動重用。
- 終端直接印出首次開啟網址；刪除檔案即可輪替，`--token` 與環境變數仍可覆寫。loopback 不受影響。
- 文件改為免手動準備憑證；VS Code 的 LAN 工作可直接啟動。
- 參考文件生成器把機器絕對路徑與 `WindowsPath`／`PosixPath` repr 正規化為 `<repo>`／`Path()`，避免 Windows 與 Arch 產出不同內容。

### 驗收

- 單元測試：缺少 token 時只產生一次並重用；既有檔案不重新產生。
- 實機 LAN：首次啟動自動產生 43 字元 token 並印出網址；無 token 回 401、帶 token 回 303 換 cookie、cookie 回 200；重啟後檔案雜湊不變並可沿用。
- `render_reference_docs.py --check` 一致，生成頁面不再含機器絕對路徑。

## 2026.12.3 加入 dashboard 重啟工作

**類型**: 工具 · **檔案**: `scripts/restart_dashboard.py`、`.vscode/tasks.json`、`Docs/Development.md`、`Testing/unit/test_restart_dashboard.py`

### 修改

- 新增 `restart_dashboard.py`：找出監聽指定連接埠的 process，確認命令列指向本專案的 `scripts/dashboard.py`，沿用原有 `--host`／`--peer`／`--token` 後停止並啟動。
- 停止後在同一個 task 終端前景啟動新 process，保留 Ctrl+C 與輸出；token 只走環境變數。埠由其他程式占用時拒絕。
- VS Code 新增 **OpenBuildNet: Restart dashboard** 工作。

### 驗收

- `pytest Testing/unit/test_restart_dashboard.py`：5 passed；全套 62 passed、1 skipped。
- 以 18628 實測：舊 process 被停止，新 process 保留 `--peer build-arch`，task 持續執行、可 Ctrl+C；結束 task 後連接埠釋放。
- Windows 的 `os.execv` 會讓 task 結束並留下沒有 terminal 的分離 process；改以前景子 process 加 `wait()`，task 與終端保持開啟。

## 2026.12.3 加入可選的 LAN 存取與共用 token

**類型**: 功能 · **檔案**: `scripts/dashboard.py`、`.vscode/tasks.json`、`Docs/Development.md`、`Testing/unit/test_dashboard.py`

### 修改

- dashboard 新增 `--host`（預設 `127.0.0.1`）與 `--token`／`OPENBUILDNET_DASHBOARD_TOKEN`；非 loopback 未設 token 時拒絕啟動。
- 非 loopback 請求需 Bearer、cookie 或 query token；首次 `/?token=` 設定 HttpOnly、SameSite=Strict cookie 並以 303 導向 `/`。
- Host 白名單由實際綁定位址、hostname 與本機 IPv4 組成，不使用萬用字元；UI 顯示實際存取網址與 LAN 提示。
- 綁定 `0.0.0.0` 時優先以預設路由 IP 顯示網址，避免列到 VPN 或 WSL 介面。
- `LOOPBACK_HOSTS` 使用 tuple，避免 pdoc 對 set repr 的順序不穩定而造成生成文件漂移。
- VS Code 新增 **OpenBuildNet: Start dashboard (LAN)** 工作；文件補上防火牆與 token 設定。

### 驗收

- LAN 實測：`http://127.0.0.1:18624/` 無 token 回 200；`http://192.168.0.102:18624/` 無 token 回 401；`?token=secret` 回 303 並設定 cookie；帶 cookie 回 200；錯誤 token 回 401；`Host: evil.test` 回 403；靜態資產同樣受保護。
- `server.host=192.168.0.102`、`lan=true`；本機卡片顯示「http://192.168.0.102:18624（LAN · 需 token）」。
- `pytest Testing`：57 passed、1 skipped；UI 檢查 10 項通過，證據在 `data/runs/20261203T122712Z-dashboard-ui/`。

## 2026.12.3 顯示診斷 process、執行環境與版本狀態

**類型**: 功能 · **檔案**: `scripts/openbuildnet_peer.py`、`scripts/dashboard.py`、`web/app.js`、`Docs/`、`Testing/`

### 修改

- diagnostics 新增 `runtime`（本次請求 PID、Python、executable、hostname、machine、cwd、containerized）與 `monitor_service`（state、pid、since）。
- `/api/status` 新增 `server`：PID、啟動時間、連接埠、Python、script、啟動版本與磁碟版本（每 30 秒重查）。
- 本機卡片顯示 process 資訊；啟動後磁碟版本改變時提示重啟。
- worker 卡片顯示「診斷：主機原生／容器內」、本次請求 PID、監看服務狀態，以及執行中任務的 Docker 容器名稱。
- 監看服務時間由 systemd unix timestamp 轉成 UTC ISO，前端以 zh-TW 格式顯示。
- 資源監看測試的 2 秒等待期限放寬到 5 秒，避免滿載時誤判逾時。

### 驗收

- `pytest Testing`：56 passed、1 skipped。
- 實機 build-arch 部署後，診斷回報 runtime 與 monitor_service；監看服務顯示 PID 與 `2026/12/3 20:10:22`。
- 執行中的 dashboard（啟動版本 `f2baa62`）在磁碟更新到 `149f0da` 後顯示「本機程式已更新」；worker 顯示版本不同。重啟 dashboard 後兩個提示消失，兩邊同為 `149f0da`。
- UI 檢查 10 項通過，證據在 `data/runs/20261203T121125Z-dashboard-ui/`；版本差異提示的證據在 `20261203T121105Z-dashboard-ui/`。

## 2026.12.3 加入 worker 原子部署與回滾

**類型**: 功能 · **檔案**: `scripts/deploy_worker.py`、`.vscode/`、`Docs/`、`Testing/unit/test_deploy_worker.py`

### 修改

- 新增 `deploy_worker.py`：封裝扁平 release、上傳到 `releases/<UTC>-<commit>/`，以 `releases/current` 符號連結原子切換。
- 第一次部署把舊扁平檔案移到 `releases/legacy-<id>/`；穩定路徑改為指向 `current` 的符號連結，SSH 強制命令不變。
- 部署後以 `capabilities` 核對 `worker_version.commit`；不符或安裝失敗會切回上一版。scripts／schemas 未提交時預設拒絕。
- `rollback` 切換到最近一個非目前版本，排除 legacy 與 `current.tmp`。
- VS Code 新增 Check worker version、Deploy worker、Rollback worker 工作，以及部署腳本的除錯設定。

### 驗收

- `pytest Testing`：含新增的 9 項部署測試；`.vscode` 兩個 JSON 以 `json.load` 驗證。
- 實機 `deploy build-arch` 成功，`status` 回報本機與 worker 都是 `2cbf04c`；monitor 服務於部署時間重啟（ActiveEnterTimestamp 19:54:15）。
- 實機 `rollback build-arch` 切到 `261214d` 並通過 capabilities 驗證；`status` 正確回傳 1。再次部署後回到 `2cbf04c`。
- 首次部署發現 `releases/current` 的相對連結目標多寫了 `releases/`，rollback 也有同樣問題；修正後重新部署。期間接收端短暫無法執行，修復後恢復。另修正 Windows 傳送 bash 腳本時的 CRLF 問題。
- dashboard 顯示 `worker 版本 2cbf04c（bundle）`，無版本差異提示。

## 2026.12.3 加入 worker 版本識別與 status 比對

**類型**: 功能 · **檔案**: `scripts/version_info.py`、`scripts/openbuildnet_peer.py`、`scripts/dashboard.py`、`web/app.js`、`scripts/Send-ArchDevelopmentSnapshot.ps1`、`Docs/`、`Testing/`

### 修改

- 新增 `version_info.py`：部署目錄讀取 `version.json`，開發目錄回退到 git；未提交變更只看 `scripts`／`schemas`。
- `capabilities` 與 `diagnostics` 回報 `worker_version`；`DiagnosticsReply` 新增欄位與公開的 `WorkerVersion` 型別。
- CLI 新增 `status <peer>`，比對本機與 worker；commit 不同、worker 未回報或本機有未提交變更時回傳 1。
- dashboard 顯示本機與 worker 版本；worker 未回報或 commit 不同時在卡片提示。
- 快照腳本改在 `data/runs/<UTC>-worker-bundle/` 保留 payload 與 `version.json`，新增 `-PackageOnly` 只做本機封裝。
- 安裝文件補上 `version_info.py`、`version.json` 與 `status` 用法。

### 驗收

- `status build-arch`：本機 `4a1dbae`（dirty）、worker 未回報版本，回傳 1；符合目前 Arch 仍是舊後端的狀態。
- `-PackageOnly` 封裝：`payload/version.json` 記錄 commit、dirty 與建置時間，壓縮檔根目錄含 `version.json` 與 `scripts/version_info.py`。
- dashboard 實測：`/api/status` 回報本機版本，worker 無版本時顯示「未回報版本」提示；UI 檢查 7 項通過。
- `pytest Testing`：44 passed、1 skipped；pdoc 生成與 `--check` 一致。

## 2026.12.3 加入 VS Code 建置 API 參考工作

**類型**: 工具 · **檔案**: `.vscode/tasks.json`、`Docs/Development.md`、`Docs/reference/README.md`

### 修改

- 新增工作 **OpenBuildNet: Build API reference**，以專案 `.venv` 執行 `scripts/render_reference_docs.py`。
- 開發手冊與參考文件補上工作入口，以及修改 docstring 後應重新生成並提交的時機。

### 驗收

- `.vscode/tasks.json` 以 `json.load` 驗證通過。
- 工作指令與實際執行等價：重新生成後 `--check` 回報一致。

## 2026.12.3 加入文件站的 VS Code 啟動入口

**類型**: 工具 · **檔案**: `.vscode/launch.json`、`.vscode/tasks.json`、`requirements-docs.txt`、`Docs/Development.md`

### 修改

- `launch.json` 新增「OpenBuildNet: 文件站（changelogkit）」，以專案 `.venv` 執行 `python -m changelogkit serve`。
- `tasks.json` 新增工作 **OpenBuildNet: Serve docs site**。
- `requirements-docs.txt` 加入 changelogkit 版本範圍，讓 `.venv` 與系統安裝一致。
- 開發手冊補文件站啟動方式，並註明 `serve` 啟動時讀取設定，修改 `.changelog.toml` 或重新生成 API 後要重啟。

### 驗收

- `.venv` 的 `python -m changelogkit serve` 啟動後，首頁含「Python API 參考」入口，`/api-docs/pydoc/index.html` 回 200。
- 先前在 8710 執行的舊站沒有這個入口；重新啟動後才出現，確認設定與生成目錄都在啟動時載入。

## 2026.12.3 對齊 API 文件掛載與 smoke 輸出位置

**類型**: 工具 · **檔案**: `.changelog.toml`、`Testing/integration/`、`data/README.md`、`Docs/Development.md`、`Testing/README.md`

### 修改

- `.changelog.toml` 的 API 文件掛載改指向 `Docs/reference/api`，與 pdoc 生成目錄、repo 連結及漂移檢查一致；`kind = "pydoc"` 只是提示，實際掛載依 `html`。
- 單節點 smoke 腳本預設輸出改到 `data/runs/<UTC>-single-node-<案例>-<id>/`，不再寫入系統暫存；新增 `-OutputRoot` 參數。
- 統一測試入口以 `-OutputRoot` 指向暫存目錄，測試結束自動清除，不累積在 `data/runs`。

### 驗收

- 手動執行 `Test-SingleNodeDocker.ps1`：輸出 `data/runs/20261203T111641Z-single-node-success-dca792bd/`，`result.txt` 內容為 `OpenBuildNet smoke test`。
- `pytest Testing/integration/test_docker_smoke.py`：4 個子案例通過，執行前後 `data/runs` 目錄數不變（8 → 8）。
- `changelogkit serve` 後 `/api-docs/pydoc/index.html` 與 `/api-docs/pydoc/openbuildnet_peer.html` 均回 200。

## 2026.12.3 加入 dashboard 的 VS Code 啟動設定

**類型**: 工具 · **檔案**: `.vscode/launch.json`、`.vscode/tasks.json`、`Docs/Development.md`

### 修改

- 新增 `launch.json`：僅本機、含 SSH worker（啟動時詢問管理別名，預設 `build-arch`）與目前檔案三種 debugpy 設定。
- 新增工作 `OpenBuildNet: Start dashboard`，沿用專案 `.venv`、預設埠 18620。
- 開發手冊補上啟動方式、`--peer` 用法與同埠只能一個實例的限制。

### 驗收

- `.vscode/launch.json` 與 `.vscode/tasks.json` 以 `json.load` 驗證通過。
- `dashboard.py --help` 接受設定中的參數；dashboard 頁面行為已於同日取樣狀態驗收實際載入。

## 2026.12.3 診斷回覆欄位收進型別契約

**類型**: 重構 · **檔案**: `scripts/openbuildnet_peer.py`、`Docs/reference/`、`Testing/unit/test_diagnostics_contract.py`

### 修改

- 新增公開的 `DiagnosticsReply`、`Admission`、`ActiveTask` 與 `WorkspacePolicy` TypedDict，欄位說明寫在 docstring，隨 API 參考生成。
- `Testing/unit/test_diagnostics_contract.py` 比對 diagnostics 實際回覆的鍵集合與型別宣告；新增欄位未同步時測試失敗。
- `worker-diagnostics.md` 不再複述欄位清單，只保留操作判讀與實測，欄位連結到生成的 `DiagnosticsReply`。

### 驗收

- `pytest Testing`：33 passed、1 skipped；pdoc 漂移檢查通過。
- 生成頁面已包含 `DiagnosticsReply` 錨點，`worker-diagnostics.md` 的連結可直接定位。

## 2026.12.3 補上 worker 取樣狀態與生成式 API 參考

**類型**: 功能 · **檔案**: `scripts/dashboard.py`、`web/app.js`、`web/index.html`、`scripts/render_reference_docs.py`、`Docs/reference/`、`Testing/unit/`、`Testing/ui/`

### 修改

- `/api/status` 的每個 peer 新增 `next_check_at`、`checking` 與 `failures`。取樣開始即寫入排程與取樣中狀態，慢查詢不再被當成失敗；失敗時保留 `last_success` 與最後有效讀值，連續失敗次數成功後歸零。
- 設備監控改用 3 秒同步狀態快照、每秒更新倒數，任務索引維持 15 秒。頁首「更新」改為「畫面讀取」，失敗時顯示取樣時間、連續失敗次數與下次重試，過期資料才標示「最後讀值」。
- 狀態重繪會保留已展開的診斷面板，避免每 3 秒被收合。
- API 參考改由 pdoc 依 `scripts` 的 docstring 與型別註解生成到 `Docs/reference/api`；`--check` 與 `Testing/unit/test_reference_docs.py` 在未重新生成時失敗。手寫文件只保留操作流程與實測結果。

### 驗收

- `python -m pytest Testing`：31 passed、1 skipped（Windows 的 Linux inotify 案例）；pdoc 漂移檢查通過。
- 以 `Testing/ui/dashboard_sampling_check.js` 在 18623 載入頁面：可接單節點顯示「下次取樣 9 秒後（19:02:33）」，倒數由 12 秒遞減至 9 秒；不存在的 SSH 別名顯示「19:02:19 取樣失敗 · 連續 1 次 · 9 秒後重試」與最後有效時間。展開後的診斷面板在 3 秒重繪後仍保持展開，5 項檢查全部通過。證據保存在 `data/runs/20261203T110219Z-dashboard-ui/`，沿用 `data/runs` 的本機保留規則，不寫入系統暫存。
- 全量測試第一次在資源監看案例出現一次 2 秒等待逾時（`monitor did not publish pressure`），單獨重跑與再次全量皆通過；本次未修改該案例。

## 2026.12.01 Arch 實機驗證 worker 資源配額

已核對 RAM 與磁碟配額邊界、跨程序查詢執行中保留量，以及歷史任務檔案的邏輯大小。量測與拒絕條件見 [Worker 資源規格](WorkerResources.md#20261201-arch-配額實機驗收)。

## 2026.11.29 驗收清理失敗後持久停接

Arch 隔離接收程序已驗證清理失敗、跨 SSH 連線停接、移除殘留後恢復建構及產物回傳。新增 [worker 診斷參考](reference/worker-diagnostics.md)。

## 2026.11.29 補充建構能力匹配、翻譯與上下文切換規劃

**類型**: 規劃 · **檔案**: `TODO.md`、`Docs/ServiceContract.md`

### 修改

- 依目前在線的執行環境探測工具鏈，分別記錄主機與建構目標架構。以 Intel x86_64 雙系統切換、多套 Xcode 各自配備的 SDK，以及歷史建構所需的精確版本作為待驗收情境。
- 將翻譯能力納入 ai.inference，記錄語言、術語表、原文與格式保留、未譯片段及資料轉送授權。文件級翻譯工作流程由 ai.agent 組合。
- 補充活動上下文與歷史資料的保留條件、摘要切換前的核對及失敗回復方式。驗收涵蓋工具結果尚未返回、使用者修正及反覆摘要造成的遺失。

---

## 2026.11.24 盤點 worker 資源保護驗收缺口

**類型**: 規劃 · **檔案**: `Docs/WorkerResources.md`、`TODO.md`

### 修改

- 核對資源量測、RAM／swap 限制、配額帳務、磁碟硬上限與 Windows 支援現況，記錄接續驗收順序。
- 將清理失敗後仍釋放接單名額列為優先修補，規劃持久停接、殘留診斷及確認清理後恢復。
- 本次 Windows 單元入口 12 項通過、1 項 Linux inotify 略過；未重跑 Docker 整合與 Arch 實機，尚未修改執行邏輯。

---

## 2026.11.24 規劃自訂模型執行環境接入

**類型**: 規劃 · **檔案**: `TODO.md`、`Docs/ServiceContract.md`

### 修改

- 將既有推論 API 與自行以 PyTorch／Transformers 載入模型的程式納入 ai.inference 適配層待辦。
- 補充能力協商、生命週期、取消確認、程序崩潰、權限邊界，以及 Python 參考適配器與共用相容性驗收規劃。
- 本次僅更新文件，尚未提供接入協定或執行程式。

---

## 2026.11.24 規劃上下文管理與分層快取

**類型**: 規劃 · **檔案**: `TODO.md`、`Docs/ServiceContract.md`

### 修改

- 新增上下文管理、推論 KV cache 分層與跨節點快取待辦，區分模型窗口、服務限制與客戶端整理門檻。
- 補充專用模型整理、MCP 檢索與證據回查，以及快取相容性、租戶隔離、配額、租期及失聯重建的驗收邊界。
- 細化依任務階段整理、語意冷熱記憶與實體儲存分離、活動內容保留及緊急整理政策；補上候選上下文驗證、版本切換、復原與資訊保留的驗收項目。
- 本次僅更新規劃，尚未實作；近期仍優先完成 worker 資源保護與離線容錯。

---

## 2026.11.21 規劃模型訓練服務與生命週期

**類型**: 規劃 · **檔案**: `TODO.md`、`Docs/ServiceContract.md`

### 修改

- 新增模型訓練、AutoML 評估協調與模型登錄的後續待辦，涵蓋非 LLM 模型、資源預算、檢查點及驗收條件。
- 區分節點、模型版本、服務部署與研究 Agent，記錄資料授權、審核、部署、停用及回滾邊界。
- 本次僅補設計規劃，服務名稱與專屬契約待確認；近期仍先完成 worker 資源保護。

---

## 2026.11.18 20:19 新增 Git 檔案搬移指南

**類型**: 文件 · **檔案**: `Docs/development/git-file-moves.md`

### 修改

- 說明 git mv 與手動搬移後更新索引的操作，包含舊、新路徑一併暫存及 R／RM／A 狀態判讀。
- 補充重新命名相似度的顯示門檻、提交前核對及搬移後的引用更新，加入開發導覽與文件分組。

**相關文件**: Docs/development/README.md

---

## 2026.11.18 09:43 修正測試型別檢查並補開發教程導覽

**類型**: 改善 · **檔案**: `Testing/unit/test_peer_resources.py`、`Docs/Development.md`、`Docs/development/`

### 修改

- 在監看報告與資源拒絕結果使用前加入明確的 None 斷言，保留可選回傳型別的契約。該檔 Pyright 回報 0 errors、0 warnings，pytest 為 6 passed、1 skipped。
- 開發手冊補齊 Windows／Arch 的 .venv 建立、依賴安裝、VS Code 解譯器選擇、套件路徑核對與測試入口。
- 參考 SRS 教程的分層方式，新增開發文件導覽、環境與測試教程，以及新增 worker 診斷欄位的練習草案。已檢查相對連結與文件分組；示範欄位供開發者自行套用。

**相關文件**: Docs/development/README.md、Docs/development/tutorial/README.md、Testing/README.md

---

## 2026.11.18 09:21 集中測試入口並統一中文註釋

**類型**: 改善 · **檔案**: `Testing/`、`.vscode/settings.json`、`.vscode/tasks.json`、`scripts/`

### 修改

- 將原有 Python 單元與整合測試搬至 Testing/unit 和 Testing/integration，PowerShell Docker 基線亦集中於整合測試並由主入口探索。
- 新增 Testing/run_tests.py，支援全部、單元及整合測試，並驗證 pytest 可探索同一批案例。更新 VS Code 任務、操作文件與遠端快照的引用路徑。
- 建立專案 .venv 與測試依賴清單，VS Code 預設使用此環境。已確認 jsonschema、referencing 與 pytest 可匯入；先前已選定其他環境的編輯器仍需切換解譯器。
- 程式與測試採中文說明，保留英文識別字及技術名稱；統一入口以 UTF-8 顯示中文測試用途。
- Windows 與 Arch 統一入口各通過 17 項測試中的可執行項目，各略過一項平台需求。Windows pytest 回報 16 passed、1 skipped，並通過 20 個 subtests。

**相關文件**: Testing/README.md、Docs/Development.md、Docs/WindowsArchSSH.md

---

## 2026.11.18 09:07 接入根建構請求的身分綁定與授權查證

**類型**: 新增 · **檔案**: `scripts/authorized_receiver.py`、`scripts/build_authorization.py`、`scripts/contract_validation.py`、`schemas/build-policy.schema.json`、`schemas/build-task.schema.json`

### 修改

- 受限 SSH 入口由強制命令綁定 caller_id，檢查本地政策、服務、授權主體、修訂、撤銷、時效與操作範圍，並在接單鎖內重新查證。
- 新增 invoke 入口與持久請求收據，相同 ID 及內容重送會回傳既有結果，不同內容會拒絕。未完成的執行回報待查證。
- 建構時限受請求及授權到期時間約束。先支援內嵌輸入的根 submit／diagnostics，引用式輸入、委派及其他操作明確拒絕。
- Windows 與 Arch 授權回歸通過，已透過專用受限金鑰驗證建構、重送、身分偽造與政策修訂拒絕，以及舊格式繞過拒絕。開發授權設定為 24 小時。
- 契約驗證共用本機 Schema 載入器，新增獨立依賴清單；快照上傳包含 Schema 與依賴清單。版本協商處理器及執行中即時撤銷仍待實作。

**相關文件**: Docs/RequestContract.md、Docs/WindowsArchSSH.md

---

## 2026.11.18 08:42 新增請求授權與版本協商草案

**類型**: 新增 · **檔案**: `schemas/service-request.schema.json`、`schemas/negotiation.schema.json`、`scripts/validate_contract.py`、`examples/requests/`、`examples/negotiation/`

### 修改

- 定義請求身分、目標服務、授權紀錄引用、政策修訂、有效期限及委派限制，授權查證方式列入接收端後續實作。
- 新增版本提案與接受／拒絕回覆的結構，明確列出版本交集、回覆關聯及時效的語意檢查。
- 新增使用本機 Schema 參照並啟用日期檢查的驗證工具。六份範例通過，十二種錯誤請求與協商資料被拒絕。現有 SSH 執行流程的遷移與授權處理器待實作。

**相關文件**: Docs/RequestContract.md、Docs/ServiceContract.md

---

## 2026.11.18 08:29 補錄節點服務契約與資料結構草案

**類型**: 新增 · **檔案**: `Docs/ServiceContract.md`、`schemas/service-description.schema.json`、`examples/services/`、`TODO.md`

### 修改

- 定義以能力為基礎的聯邦協作，模型規模、能力與 Agent 角色分別宣告，服務涵蓋建構、推論、Agent、協調及 MCP。
- 整理版本協商、政策修訂、授權交集、委派邊界及請求生命週期，標明現有 build 介面的實作差距。
- 新增 0.1-draft1 服務描述 Schema 與 build.runner、ai.inference 範例。結構及日期格式驗證通過，十種錯誤描述被拒絕。接收端語意驗證與請求授權契約仍待實作。

**相關文件**: Docs/ServiceContract.md

---

## 2026.11.18 08:29 補錄輸入與輸出容量保護

**類型**: 改善 · **檔案**: `scripts/bounded_process.py`、`scripts/openbuildnet.py`、`scripts/openbuildnet_peer.py`、`scripts/test_openbuildnet.py`

### 修改

- 輸入快照限制為 64 個檔案與 4 MiB，超出時在建立任務目錄與容器前拒絕。
- 建構日誌限制為 1 MiB，超限停止容器並回報 log_limit_exceeded。容器使用 none 日誌驅動，由執行器保存日誌。
- 產物限制為 8 MiB，收集暫存封存檔亦設上限，超出時回報 artifact_limit_exceeded；接單暫存需求調整為 16 MiB。
- Windows 與 Arch 通過超限、原有執行案例及清理驗收，另經 SSH 確認日誌超限後能執行下一筆正常建構。工作區寫入硬配額仍待選定儲存方案。

**相關文件**: Docs/WorkerResources.md、Docs/Development.md

---

## 2026.11.18 08:29 補錄資源事件監看與常駐服務

**類型**: 新增 · **檔案**: `scripts/worker_events.py`、`scripts/openbuildnet-monitor.service`、`scripts/openbuildnet_peer.py`、`scripts/test_peer_resources.py`

### 修改

- Arch 接入 PSI 記憶體／I/O 壓力通知及容器 cgroup memory.events，記錄事件計數、監看方式與訂閱失敗原因。
- 執行中預設每 10 秒輕量核對容量，接近保留線或資源壓力時改為 2 秒。空閒服務以 15 分鐘完整核對保底，可配置為 30 分鐘，事件失效時降級為短週期。
- 以 SQLite 共用停接與恢復判定，預設恢復餘裕為 64 MiB、觀察期為 30 秒，報告隨任務結果保存。
- Arch 七項回歸通過；Windows 通過可執行項目，Linux inotify 案例略過。實際取得容器 OOM 事件，常駐使用者服務已啟動。長週期採縮短間隔驗證，開機未登入的服務存續待驗收。

**相關文件**: Docs/WorkerResources.md、Docs/WindowsArchSSH.md

---

## 2026.11.18 08:29 補錄 RAM 與 swap 限制驗收

**類型**: 改善 · **檔案**: `scripts/openbuildnet.py`、`scripts/test_openbuildnet.py`

### 修改

- 容器 RAM 上限為 128 MiB，memory-swap 設為相同值，容器 swap 額度為零。
- 依 Docker 的 OOMKilled 判定記憶體超限，任務回報 failed 與 memory_limit_exceeded。
- Arch 已核對 cgroup memory.max 與 memory.swap.max，Windows 與 Arch 均驗證 OOM、容器清理及後續正常任務。

**相關文件**: Docs/Development.md

---

## 2026.11.18 08:29 補錄 Arch 資源量測與接單檢查

**類型**: 新增 · **檔案**: `scripts/openbuildnet_peer.py`、`Docs/WorkerResources.md`

### 修改

- 診斷回報 MemAvailable、任務資料、輸入暫存、Docker 及 containerd 所在檔案系統的可用容量，附來源、時間及共同容量範圍。
- 接單鎖內檢查 RAM 與磁碟餘裕，共用檔案系統合併計算。支援系統保留量設定及資源不足的拒絕原因。
- 已核對 Arch 本機讀值並完成派工驗收。Windows Docker Desktop 的資源量測仍待接入，完整配額及工作區硬上限仍有待辦。

**相關文件**: Docs/WorkerResources.md

---

## 2026.11.18 08:29 補錄雙節點派工與操作文件

**類型**: 新增 · **檔案**: `scripts/openbuildnet_peer.py`、`scripts/Send-ArchDevelopmentSnapshot.ps1`、`Docs/WindowsArchSSH.md`、`Docs/UseCases/`

### 修改

- 透過手動授權的 SSH 節點查詢能力、提交任務及回傳日誌和產物，提供單一遠端名額與滿載拒絕。
- Windows → Arch 與 Arch → Windows 的實際派工已通過，另驗證滿載拒絕、執行中任務 ID、狀態及開始時間。
- 新增 Windows 快照上傳與遠端測試腳本，補充 VS Code Remote SSH、合蓋睡眠、多系統重新開機及服務操作指南；已實測指定 Arch 筆電合蓋後 SSH 可用。
- 收錄 iOS／macOS 與 Windows → Linux 應用場景，補充設備、網路、電源、工具鏈與 IDE 診斷的後續規劃。
- 修正產物 extractfile 回傳空值時的處理，既有 Docker 執行驗收通過。

**相關文件**: Docs/Development.md、Docs/WindowsArchSSH.md、Docs/UseCases/README.md

---

## 2026.11.17 03:11 補上指定產物缺失的驗收

**類型**: 新增 · **檔案**: `scripts/test_openbuildnet.py`

### 修改 - 命令退出碼為 0 但缺少指定產物時，驗證任務失敗且仍可依 ID 查回退出碼與日誌

---

## 2026.11.17 03:09 加入本機執行器端到端驗收

**類型**: 新增 · **檔案**: `scripts/test_openbuildnet.py`

### 修改 - 透過 CLI 驗證成功、非零退出與逾時，並以任務 ID 重新查詢結果

**相關文件**: Docs/Development.md

---

## 2026.11.17 03:00 新增本機 JSON 任務執行器

**類型**: 新增 · **檔案**: `scripts/openbuildnet.py`

### 修改 - 使用專用 Docker 映像執行本機任務，依任務 ID 讀取狀態、日誌、退出碼與產物路徑

**相關文件**: Docs/Development.md

---

## 2026.11.17 02:55 完成單節點 Docker 測試基線驗收

**類型**: 新增 · **檔案**: `scripts/Test-SingleNodeDocker.ps1`

### 修改 - 專用映像實跑通過成功（退出碼 0 並核對 result.txt）、非零退出（7）、逾時（timed_out）及隔離（isolation_verified）四個案例

---

## 2026.11.17 02:52 新增容器內隔離測試

**類型**: 新增 · **檔案**: `scripts/Test-SingleNodeDocker.ps1`

### 修改 - 檢查主機測試檔、Docker socket 與容器網路介面的可見性

**相關文件**: Docs/Development.md

---

## 2026.11.17 02:51 檢查單節點測試容器的隔離設定

**類型**: 新增 · **檔案**: `scripts/Test-SingleNodeDocker.ps1`

### 修改 - 啟動前確認網路模式為 none、未啟用 privileged mode，且沒有掛載

**相關文件**: Docs/Development.md

---

## 2026.11.17 02:41 設定 ChangelogKit 文件分組與顏色

**類型**: 新增 · **檔案**: `.changelog.toml`

### 修改 - 開發指南使用藍色，架構與規格使用紫色，其餘文件顯示在其他

---

## 2026.11.17 02:36 新增單節點逾時驗證

**類型**: 新增 · **檔案**: `scripts/Test-SingleNodeDocker.ps1`

### 修改 - 驗證逾時後停止容器並保留日誌

- 以 `-TestTimeout` 啟動預計執行 60 秒的任務，3 秒後確認仍在執行，再停止容器並確認已結束。
- 通過時回報 `timed_out`，且 `build.log` 包含 `build-started`。
- 開發手冊新增執行指令。此案例已在 Docker Desktop 實跑通過。

---

## 2026.11.17 02:32 新增單節點非零退出驗證

**類型**: 新增 · **檔案**: `scripts/Test-SingleNodeDocker.ps1`

### 修改 - 驗證容器退出碼 7 與標準錯誤日誌

- `-TestFailure` 讓容器向標準錯誤輸出 `build-failed`，並以 7 結束。
- 驗證腳本比對容器退出碼與日誌，吻合時測試通過。7 是測試指定值。

---

## 2026.11.17 02:20 加入 VS Code 開發任務與操作手冊

**類型**: 新增 · **檔案**: `.vscode/tasks.json`

### 修改 - 提供映像建置、單節點測試及依序執行的入口

- 提供獨立的映像建置與單節點測試 Task，以及先建置再測試的預設測試任務。
- 開發手冊涵蓋環境需求、終端指令、輸出目錄與 Docker 連線排查。README 加入手冊連結。

**相關文件**: Docs/Development.md

---

## 2026.11.17 02:18 固定單節點開發測試映像

**類型**: 新增 · **檔案**: `docker/dev/Dockerfile`

### 修改 - 固定 Alpine 基礎映像並將 Docker 驗證腳本預設指向專用映像

- 新增單節點成功案例。在停用網路的 Linux 容器內將固定輸入寫成 `result.txt`，並驗證產物內容與退出碼 0。
- 腳本輸出任務 ID 與日誌、產物所在目錄，每次使用獨立容器並在結束後清理。
- `docker/dev/Dockerfile` 以 digest 固定 Alpine 3.22。腳本預設使用本機的 `openbuildnet-dev:v0.1`，禁止執行測試時隱式拉取映像。
- 原始 Alpine 成功案例已實跑通過。切換至專用映像後已重跑通過。

---

## 2026.11.17 02:13 定義 v0.1 單節點執行規格

**類型**: 新增 · **檔案**: `Docs/SingleNodeExecution.md`

### 修改 - 定義任務輸入、執行狀態、隔離邊界與驗收條件

- 定義固定輸入快照、執行環境、命令參數、時限、產物路徑，以及任務 ID 與執行 ID。
- 規格涵蓋排隊、執行、成功、失敗與逾時狀態，以及日誌、退出碼和產物的交付。
- 從 TODO.md 連到規格，單節點里程碑待實作與驗收。

---

## 2026.11.17 01:51 建立 OpenBuildNet v0.1 專案待辦

**類型**: 新增 · **檔案**: `TODO.md`

### 問題 - 需要在 repo 根目錄記錄 v0.1 的開發順序與驗收條件

### 修改 - 建立 TODO.md 並記錄專案基線、里程碑與後續規劃

- 記錄 Git repo 與 Docs/ 基線，依序追蹤單節點執行、雙節點派工與節點失聯重試。
- 使用 ChangelogKit 建立 `Docs/ChangeHistory.md` 並讀回首筆紀錄。

---
