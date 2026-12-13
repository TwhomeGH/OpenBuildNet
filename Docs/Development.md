# OpenBuildNet 開發手冊

從[開發文件導覽](development/README.md)選擇操作入口；需要照著完成第一個改動時，參考[開發教程](development/tutorial/README.md)。

## 本機環境

準備 Git、PowerShell 7，以及已啟動的 Docker Desktop（Linux 容器模式）。在同一個 VS Code 終端執行 `docker info --format '{{.OSType}}'`，應回傳 `linux`。

## Python 開發環境與 .venv

準備 Python 3.10 以上與 uv。首次在 repo 根目錄建立專案環境並安裝測試依賴。

```powershell
uv venv --python python .venv
uv pip install --python .venv/Scripts/python.exe -r Testing/requirements.txt
.venv/Scripts/python.exe -c "import sys, jsonschema, referencing; print(sys.executable); print(jsonschema.__file__); print(referencing.__file__)"
```

確認輸出的解譯器及套件都來自本專案的 .venv。環境已存在時執行第二條指令更新依賴即可。若未使用 uv，可用 `python -m venv .venv` 建立環境，再用 `.venv/Scripts/python.exe -m pip install -r Testing/requirements.txt`。

在 VS Code 按 Ctrl+Shift+P，執行 **Python: Select Interpreter**，選擇 `F:\OpenBuildNet\.venv\Scripts\python.exe`，其他安裝位置依實際 repo 路徑調整。.vscode/settings.json 的預設路徑用於初次選擇；工作區已有選擇時需手動切換一次。若 Pylance 仍保留舊診斷，執行 **Developer: Reload Window** 後重新確認所選解譯器。[VS Code Python 設定](https://code.visualstudio.com/docs/python/settings-reference)

在遠端 Arch 視窗中，建立並選擇該遠端專案自己的 `.venv/bin/python`。使用 `python -m venv .venv` 建立，再執行 `.venv/bin/python -m pip install -r Testing/requirements.txt`。套件需要安裝到 VS Code 目前選定的環境，遠端使用各自的檔案與 Python。

確認環境後執行以下指令。完整範圍與 Docker 前置條件見[測試說明](../Testing/README.md)。

```powershell
.venv/Scripts/python.exe -B Testing/run_tests.py --suite unit
.venv/Scripts/python.exe -B -m pytest Testing/unit -q
```

## VS Code 任務

開啟 OpenBuildNet repo 根目錄，從命令面板選擇 **Tasks: Run Task**。

| 任務 | 用途 |
| --- | --- |
| OpenBuildNet: Build dev image | 用 `docker/dev/Dockerfile` 建置本機映像 `openbuildnet-dev:v0.1`。 |
| OpenBuildNet: Run single-node smoke test | 沿用已建置的映像，執行單節點成功案例。 |
| OpenBuildNet: Run all tests | 使用專案 .venv 執行 Testing 的統一入口。 |
| OpenBuildNet: Build and test | 依序建置映像並執行測試。首次使用或改過 Dockerfile 時可直接跑這個任務。 |

也可在 repo 根目錄執行：

```powershell
docker build -t openbuildnet-dev:v0.1 docker/dev
pwsh -NoProfile -File Testing/integration/Test-SingleNodeDocker.ps1
```

## 查看測試結果

測試建立獨立的 Linux 容器，停用容器網路，複製固定輸入並回收產物。成功時終端顯示 `TaskId`、`ExitCode`（應為 0）與 `OutputDirectory`。輸出位於 `data/runs/<UTC>-single-node-<案例>-<id>/`，不再寫入系統暫存；統一入口的 Smoke 案例使用暫存目錄並在結束後清除。到該目錄查看 `build.log` 與 `result.txt`。

Docker 回報連線權限錯誤時，先用 `docker info` 確認 VS Code 終端可存取引擎。找不到本機映像時，先執行 **Build dev image** 或 **Build and test**。

後續測試依[單節點執行規格](SingleNodeExecution.md)加入非零退出、逾時及隔離驗收。新增案例時沿用目前的開發映像與獨立測試容器。

## 非零退出測試

建置開發映像後，在 repo 根目錄執行：

```powershell
pwsh -NoProfile -File Testing/integration/Test-SingleNodeDocker.ps1 -TestFailure
```

容器應回傳退出碼 7，且輸出目錄的 `build.log` 應包含 `build-failed`。兩者吻合時，驗證腳本本身成功結束。

## 逾時測試

```powershell
pwsh -NoProfile -File Testing/integration/Test-SingleNodeDocker.ps1 -TestTimeout
```

案例啟動後等待 3 秒，確認容器仍在執行，再停止並確認容器已結束。成功時顯示 `timed_out`，輸出目錄中的 `build.log` 含有 `build-started`。

## 容器隔離設定檢查

每次測試都在啟動容器前檢查 Docker 回報的設定，要求網路模式為 `none`、未啟用 privileged mode，且沒有掛載。設定不符會中止測試。此檢查涵蓋容器配置，實際檔案與網路隔離仍需另行驗收。

## 容器內隔離測試

```powershell
pwsh -NoProfile -File Testing/integration/Test-SingleNodeDocker.ps1 -TestIsolation
```

腳本在主機輸出目錄建立測試檔，容器內確認同名檔未出現在 /tmp、Docker socket 不可見，且只有 loopback 介面。成功時顯示 `isolation_verified`，日誌包含 `isolation-ok`。

## 本機任務執行器

準備 Python 3.10 以上及已建置的開發映像。從 repo 根目錄提交範例：

```powershell
python scripts/openbuildnet.py run examples/single-node-task.json
python scripts/openbuildnet.py show <task_id>
```

將第二條指令的 `<task_id>` 換成第一條輸出的 ID。結果包含狀態、退出碼、日誌路徑及產物路徑。本版使用 JSON 內嵌文字檔作為輸入快照，支援一組命令參數及單一檔案產物。執行會等待任務結束。

### 執行器端到端驗收

所有主測試集中於 Testing，環境建立、pytest 與統一入口見[測試說明](../Testing/README.md)。VS Code 的 Build and test 任務會建置映像後執行全部測試。

程式與測試註釋採中文說明，保留英文識別字、技術名稱及 Args／Returns／Raises 標籤。函式說明交代責任、參數、結果與重要限制；行內註釋說明處理原因。

建置開發映像後執行 `python -B Testing/run_tests.py --suite integration`。驗收經由 CLI 提交成功、非零退出、逾時與產物缺失案例，並逐筆用 `show` 比對持久化結果、檢查日誌與產物。驗收使用臨時狀態目錄。

驗收另包含受限容器內的記憶體超限，以及超限後重新執行成功任務。執行器使用 128 MiB RAM 上限並將容器 swap 額度設為零。Docker 回報 `OOMKilled` 時，結果為 `failed`，原因為 `memory_limit_exceeded`。退出碼 137 本身不足以判定 OOM。測試會確認各次執行的容器已移除。

驗收也包含日誌超過 1 MiB、產物超過 8 MiB，以及輸入快照超過 64 個檔案或 4 MiB 的案例。執行器的容器採用 `none` 日誌驅動，建構日誌由本機有界串流保存到任務結果目錄。收集產物時的暫存資料也受大小限制。

## 本機觀測台

`scripts/dashboard.py` 啟動唯讀觀測台，預設 <http://127.0.0.1:18620>；若 `config/dashboard.toml` 設定 `host`，會依該值綁定。提供任務索引與設備監控，不執行派工或變更設定。

- 節點與綁定位址在 `config/dashboard.toml`：

  ```toml
  # 0.0.0.0 開放區網（需要 token）；127.0.0.1 僅本機
  host = "0.0.0.0"

  # ~/.ssh/config 的 Host 別名；本機不需要列在這裡
  peers = ["build-arch"]
  ```

- VS Code：**Dashboard（config/dashboard.toml）** 依設定啟動；**Dashboard（僅本機）** 明確使用 `--host 127.0.0.1 --no-peers`，不查 SSH。**Start dashboard** 與 **Restart dashboard** 都讀同一份 `host`／`peers`；沒有另外的 LAN 啟動工作。
- 終端機：`python -B scripts/dashboard.py --port 18620`；要暫時只開本機時加 `--host 127.0.0.1`。`--host` 明確指定時**覆寫**設定檔。
- `--peer` 明確指定時**覆寫**設定檔（不是合併）；`--no-peers` 只顯示本機；`--config` 可指定其他 TOML 檔。設定檔缺少 `host` 時回到 loopback；缺少或 `peers = []` 時只顯示本機。
- `Start dashboard` 是「埠忙碌就失敗」的單純啟動；`Restart dashboard` 會先確認 18620 的 process 是本專案的 `scripts/dashboard.py`，停止後在**同一個 task 終端前景**啟動。重啟的 host 優先序是：明確 `--host` → 設定檔 `host` → 舊 process 的 `--host` → loopback；因此設定檔的 LAN 偏好不會因重啟消失。節點仍由設定檔重讀，**不沿用舊 process 的臨時 `--peer`**；舊 process 若以 `--no-peers` 啟動，重啟仍沿用僅本機模式。Ctrl+C 可停止，日誌直接顯示。埠被其他程式占用時拒絕。
- 非預期中斷採指數退避：第一次失敗 30 秒後重試，之後 60、120、240，上限 300 秒；成功後回到 15 秒。`next_check_at` 是真正的下次重試時間，機器恢復後最多 5 分鐘內會再探測。失敗原因會區分 SSH 逾時、exit code、本機執行失敗與回覆格式錯誤。
- 計畫性移作他用時，把節點放進 `[maintenance]`，不要讓它反覆失敗：

  ```toml
  [maintenance]
  # true 表示無期限；也可用帶時區的到期時間
  build-arch = "2026-12-09T18:00:00+08:00"
  ```

  維護中的節點不啟動 SSH、不計入 `failures`，卡片顯示「維護中（暫停取樣）」並保留最後有效讀值；到期後自動恢復探測。`config/dashboard.toml` 是設定預設；設備卡片的「設為維護／恢復取樣」可在 Web 立即切換，結果寫入 `data/peer-maintenance.json`，不需要重啟，也不需要 SSH。Web override 對同一節點優先於設定檔；例如設定檔是維護，按下恢復取樣後會以 override 解除，重啟仍維持解除，直到 Web 再切換或刪除 runtime 檔。iPad／已授權 LAN 也能操作；請求需要已授權 cookie、通過 Host／Origin 檢查，並會寫入安全事件日誌。
- worker 診斷正常每 15 秒取樣；失敗時依序退避 30、60、120、240、300 秒，成功後回到 15 秒。每個 peer 由獨立 daemon 檢查，單一節點逾時不阻塞其他節點。失敗時頁面保留最後有效讀值。
- `capabilities`／`diagnostics` 回報 `protocol_version` 與 `features`；dashboard 顯示自己的協定與 worker 協定，缺失或不同時標示不相容，不當成正常。
- 批次維運讀同一份 `config/dashboard.toml`：`status --all`、`deploy --all`、`rollback --all`；部署只封裝一次，單一節點失敗不中止其他人，批次退出碼 1 表示有失敗。詳見[原子更新與回滾](WindowsArchSSH.md#批次狀態與部署)。

同一個連接埠同時只能有一個實例。除錯啟動前先停止已開著的 dashboard，否則會因位址占用失敗。

前端模組在 `web/js/`；dashboard 只放行 `/js/*.js`。更新前端後若 18620 仍是舊 process，先執行 **OpenBuildNet: Restart dashboard**，否則模組會 404。

### 時間與時區

- 檔案與 manifest 一律存 UTC：`data/runs/<UTC>-...` 的 `Z`、manifest 的 `created_at`／`built_at` 都帶 `+00:00`。
- 顯示層轉成本地時間並標示偏移：dashboard 頁尾顯示「本地 UTC±HH:MM」，部署 CLI 印出本地封裝時間；Windows 檔案總管的修改時間也是本地時間，和目錄名的 UTC 日期可能相差一天。
- 不要用本地時間改目錄名；UTC 才能跨時區與 DST 正確排序、對照日誌與 manifest。

### 平板或區網存取（選填）

預設程式仍是 loopback，但本專案的 `config/dashboard.toml` 目前設為 `host = "0.0.0.0"`，所以 Start／Restart 會直接開 LAN。要永久改回本機就改設定檔；要一次性覆寫：

```powershell
python -B scripts/dashboard.py --port 18620 --host 127.0.0.1
```

第一次啟動會自動產生 token 並寫入 `data/dashboard-token`（Git 忽略；POSIX 以 0600 建立，Windows 依使用者設定檔 ACL），終端印出 `http://<區網IP>:18620/?token=<字串>`。平板開一次後由 HttpOnly、SameSite=Lax cookie 接手，303 導向 `/?login=1`；cookie 保留 **365 天**，之後直接開 `http://<區網IP>:18620/` 即可。token 本身不會因重啟或時間自動失效；dashboard 重啟會沿用同一個 `data/dashboard-token`。Lax 讓從其他 App／書籤開啟的頂層導覽仍會帶 cookie；token 輪替的 POST 仍有 Host／Origin 檢查。

若瀏覽器清除網站資料、使用無痕模式，或 token 被重新產生，cookie 會失效。此時 LAN 的 `/` 會顯示解鎖頁，不會只回一段 401 文字；若剛登入仍被導回解鎖頁，頁面會提示瀏覽器沒有保留 cookie，請檢查網站資料或無痕模式。到主機的「設備監控 → 本機設備 → LAN 存取」面板取得 token，貼到 `/login` 即可重新解鎖。也可以直接開啟 `http://<區網IP>:18620/login`。loopback 不受影響、不需要 token；非 loopback 未帶 token 時，API 仍回 401，頁面會導向解鎖頁。Host 標頭只接受實際綁定位址、hostname 與本機 IPv4，避免 DNS rebinding。

主機端開 `http://127.0.0.1:18620/`（loopback 免 token），到「設備監控 → 本機設備」的 **LAN 存取** 面板可看到含 token 的完整網址，按「複製網址」帶到平板即可，不必手動輸入。含 token 的網址只回給 loopback；LAN 來源的 `/api/status` 不會取得 token。

面板的「重新產生 token」會原子替換 `data/dashboard-token`，舊 cookie 立即失效，其他裝置需用新網址重開；寫檔失敗時保留舊 token。只有 dashboard 自己管理的檔案 token 能從頁面輪替；以 `--token` 或 `OPENBUILDNET_DASHBOARD_TOKEN` 提供時不顯示按鈕，需改設定後重啟。terminal 先前印出的網址在輪替後會過期，以頁面顯示的為準。

CLI 等價操作（在主機 loopback 執行，不需要先取得舊 token；輸出含新 token，不要貼到公開訊息）：

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:18620/api/token/rotate |
  Select-Object -ExpandProperty url
```

這會走同一個原子輪替端點，舊 cookie 立即失效。若回 409，代表 token 由 `--token`／環境變數管理，需換設定後重啟。直接刪除 `data/dashboard-token` **不會**立即讓執行中的服務換 token；要等重啟後才重新產生。

安全事件寫入 `data/logs/dashboard-audit-<port>.ndjson`（Git 忽略；各 dashboard 實例分開），只記登入成功／失敗、未授權 API、Host／Origin 拒絕、token 輪替與維護切換；欄位包含 UTC 時間、事件、結果、來源 IP 與截斷的 User-Agent。**不記錄 token、cookie、Authorization、query string 或 request body。** 單檔 1 MiB，依序輪替為 `.1` 到 `.5`，總量約 6 MiB。設備監控會顯示最近 5 次登入；已授權的 LAN 用戶也看得到，方便從平板檢查登入失敗與來源。含 token 的 LAN 網址與 token 管理狀態仍只回 loopback。

沒有裝置清單或配對流程；首次連線本質上仍是把單一共用密鑰交給平板，輪替就是讓舊密鑰失效。Windows 防火牆需允許該連接埠的私人網路 inbound，例如以系統管理員執行：

```powershell
New-NetFirewallRule -DisplayName "OpenBuildNet dashboard" -Direction Inbound -Protocol TCP -LocalPort 18620 -Action Allow -Profile Private
```

VS Code 工作 **OpenBuildNet: Start dashboard** 會依 `config/dashboard.toml` 的 `host` 與 `peers` 啟動；目前設定為 `0.0.0.0`，因此會自動產生 token 並印在終端。若要暫時只開本機，使用 **Dashboard（僅本機）** 或加 `--host 127.0.0.1`。

## 文件站

`.changelog.toml` 驅動 changelogkit 文件站；API 參考由 pdoc 生成到 `Docs/reference/api`，掛在 `/api-docs/pydoc/`。

- 建置 API 參考：工作 **OpenBuildNet: Build API reference**，或 `python scripts/render_reference_docs.py`。修改 `scripts` 的 docstring 或型別後執行，並把 `Docs/reference/api` 的變更一起提交。
- 啟動文件站：工作 **OpenBuildNet: Serve docs site**，或在 **Run and Debug** 選「OpenBuildNet: 文件站（changelogkit）」。
- 終端機：`python -m changelogkit serve`，預設 <http://127.0.0.1:8710>。
- `serve` 在啟動時讀取設定與生成目錄。修改 `.changelog.toml` 或重新生成 API 參考後要重啟，舊站不會自動出現新入口。

## 雙節點協作

使用 Windows 開發並以 Arch Linux 筆電作為遠端節點時，先參考[從 Windows 操作 Arch Linux 建構節點](WindowsArchSSH.md)。

兩端都需有 Python、SSH 和本機開發映像。由管理員在各端的 SSH 帳號配置對方的公鑰，並讓遠端 SSH 工作階段可執行 `openbuildnet-peer receive`，其入口應轉交給 `python scripts/openbuildnet_peer.py receive`。專用金鑰可在 `authorized_keys` 設定強制命令與 `restrict`，只授權對方使用派工入口。兩端提交前都需預先驗證並登錄對方的 SSH 主機金鑰。

```powershell
python scripts/openbuildnet_peer.py capabilities build-node-b
python scripts/openbuildnet_peer.py submit build-node-b examples/single-node-task.json --platform linux/amd64
```

`--platform` 使用目標節點回報的值。每個接收端提供一個遠端執行名額，滿載或平台與映像標籤不符時拒絕派工。接受的任務同步回傳狀態、退出碼、日誌及指定產物，並在提交端目前目錄建立結果資料夾。可用 `--output` 指定既有資料夾。請求上限為 1 MiB，回傳日誌上限為 1 MiB，完整日誌留在執行節點。

更新接收端後執行 `python scripts/openbuildnet_peer.py status build-arch` 比對版本；worker 未回報、commit 不同或本機 scripts／schemas 有未提交變更時回傳 1。

接收端更新與回滾：

```powershell
python scripts/deploy_worker.py deploy build-arch
python scripts/deploy_worker.py rollback build-arch
```

部署會封裝到 `data/runs/<UTC>-<commit>-worker-release/`、上傳到 `releases/<id>/`，以 `current` 符號連結切換、重啟 monitor，再用 `capabilities` 核對 `worker_version.commit`；不符或安裝失敗會切回上一版。第一次部署會把舊的扁平檔案移到 `releases/legacy-<id>/`，`private/` 與 `contracts-venv/` 不受影響。scripts／schemas 有未提交變更時預設拒絕，需明確加 `--allow-dirty`。

驗收時先由 A 提交到 B，再由 B 提交到 A。每次核對本機收到的 `result.json`、日誌及產物，另以不相符的平台提交一次，確認節點拒絕。

### Worker 唯讀診斷

磁碟、RAM 量測與接單配額的設計見 [Worker 資源與接單規格](WorkerResources.md)。

Arch 查詢會回傳 `resource_health` 和 `admission`，分別顯示系統資源餘裕與目前是否可接單。任務執行期間的 `active_task.resource_monitor` 會定期更新並記錄狀態變化，完成後隨結果保留。可用 `python -B Testing/run_tests.py --suite unit` 驗證資源壓力、恢復、拒絕與監看結果保存，測試使用模擬讀值。

```powershell
python scripts/openbuildnet_peer.py diagnostics build-arch
```

查詢回傳節點的建構平台、映像和可用名額。執行遠端派工時，`active_task` 會包含任務 ID、`running` 狀態及 UTC 開始時間。空閒時或建構已完成且正在回傳結果時，此欄位可為 `null`。本機直接執行的任務不佔遠端名額。連線失敗會回報錯誤，接收端也需更新至支援診斷的版本。

查詢 worker 端有界派工歷史：

```powershell
python scripts/openbuildnet_peer.py history build-arch --limit 20
```

回傳 summary、最近任務與 `active_task`；`legacy` 表示由舊 `result.json` 回填，`truncated` 表示已受 1000 筆或 1 MiB 上限裁切。這份資料尚未接入 Dashboard／Web。
