# 本機任務與驗收成果

需要保留、播放與追溯的成果放在本專案 `data/runs/`，不放系統暫存目錄。
此目錄的任務輸入、影片及日誌可能含私人素材，因此 runs 全部由 Git 忽略；
這只是不提交 Git，不是備份措施。請依需要另行備份。

`data/release-signing-key.pem` 是本機 Ed25519 簽章私鑰，也由 Git 忽略；請離線備份。遺失後需更新 `config/release-public-key.pem` 與 worker 的 trust 公鑰，才可簽署新版本。

## 現有成果入口

- [設備監控 process 與版本狀態驗收](runs/20261203T121125Z-dashboard-ui/README.md)
  - [頁面截圖](runs/20261203T121125Z-dashboard-ui/screenshot.png)
  - [版本差異提示](runs/20261203T121105Z-dashboard-ui/README.md)
  - [LAN 存取與 token 驗收](runs/20261203T122712Z-dashboard-ui/README.md)
  - [LAN 首次連線與 token 輪替](runs/20261203T212913Z-dashboard-lan/README.md)
    - [主機頁面（token 已遮蔽）](runs/20261203T212913Z-dashboard-lan/host.png)
    - [平板頁面](runs/20261203T212913Z-dashboard-lan/client.png)
  - [節點設定回歸（config/dashboard.toml，未傳 --peer）](runs/20261203T215320Z-dashboard-ui/README.md)
    - [截圖](runs/20261203T215320Z-dashboard-ui/screenshot.png)
  - [本地時區與 manifest 版本顯示](runs/20261203T233713Z-dashboard-ui/README.md)
    - [截圖](runs/20261203T233713Z-dashboard-ui/screenshot.png)
  - [監控取樣並行化](runs/20261204T002224Z-monitor-concurrency/README.md)
    - [2 秒狀態](runs/20261204T002224Z-monitor-concurrency/status_at_2s.json)
    - [8 秒狀態](runs/20261204T002224Z-monitor-concurrency/status_at_8s.json)
  - [協定版本與 capabilities 驗收](runs/20261204T003453Z-protocol/protocol.md)
    - [capabilities](runs/20261204T003453Z-protocol/capabilities.json)
    - [UI 截圖](runs/20261204T003453Z-protocol/screenshot.png)
  - [Web 前端 Phase 1 格式化驗收](runs/20261204T004532Z-web-readability/README.md)
    - [取樣 UI](runs/20261204T004532Z-web-readability/sampling/README.md)
    - [LAN UI](runs/20261204T004532Z-web-readability/lan/README.md)
  - [Web 前端 Phase 2 模組拆分驗收](runs/20261204T043325Z-web-modules/README.md)
    - [取樣 UI](runs/20261204T043325Z-web-modules/sampling/README.md)
    - [LAN UI](runs/20261204T043325Z-web-modules/lan/README.md)
  - [全局 Web 總覽驗收](runs/20261204T063111Z-global-overview/README.md)
    - [正常節點](runs/20261204T063111Z-global-overview/normal/README.md)
    - [離線節點](runs/20261204T063111Z-global-overview/offline/README.md)
    - [設備監控回歸](runs/20261204T063111Z-global-overview/sampling/README.md)
  - [Web 版面安全間距與響應式](runs/20261204T070134Z-responsive-layout/README.md)
    - [桌面 1920](runs/20261204T070134Z-responsive-layout/desktop-1920/README.md)
    - [iPad 768](runs/20261204T070134Z-responsive-layout/ipad-768/README.md)
    - [手機 390](runs/20261204T070134Z-responsive-layout/mobile-390/README.md)
    - [任務頁手機](runs/20261204T070134Z-responsive-layout/tasks-mobile/screenshot.png)
  - [任務與設備頁響應式](runs/20261204T074744Z-pages-responsive/README.md)
    - [任務頁 768](runs/20261204T074744Z-pages-responsive/tasks-768/screenshot.png)
    - [任務頁 390](runs/20261204T074744Z-pages-responsive/tasks-390/screenshot.png)
    - [設備頁 768](runs/20261204T074744Z-pages-responsive/nodes-768/screenshot.png)
    - [設備頁 390](runs/20261204T074744Z-pages-responsive/nodes-390/screenshot.png)
  - [LAN 解鎖與持久 cookie](runs/20261205T234104Z-lan-login/README.md)
    - [解鎖頁](runs/20261205T234104Z-lan-login/login.png)
    - [登入後首頁](runs/20261205T234104Z-lan-login/home.png)
    - [手機解鎖頁](runs/20261205T234126Z-lan-login-mobile/login.png)
  - [安全事件與最近登入](runs/20261206T073801Z-lan-recent-lax/lan-recent-logins.png)
    - [手機登入與最近登入](runs/20261205T235410Z-lan-login-audit-mobile/recent-logins.png)
  - [Dashboard host 單一來源](runs/20261206T074951Z-dashboard-host-config/README.md)
  - [取樣退避與維護狀態](runs/20261209T033400Z-backoff-maintenance/README.md)
    - [維護中的全局總覽](runs/20261209T033400Z-backoff-maintenance/maintenance-ui/screenshot.png)
  - [Web 維護切換](runs/20261209T034815Z-maintenance-control/README.md)
    - [維護中的設備卡](runs/20261209T034815Z-maintenance-control/ui/maintenance.png)
  - [Web 派工歷史 fixture 驗收](runs/20261213T131759Z-dashboard-history/README.md)
    - [手機歷史頁](runs/20261213T211804Z-dashboard-history-mobile/README.md)
  - [版本比對精度與內容雜湊驗收](runs/20261204T045021Z-version-content/README.md)
    - [部署前狀態](runs/20261204T045021Z-version-content/status_before.txt)
    - [部署後狀態](runs/20261204T045021Z-version-content/status_after.txt)
  - [Manifest 簽章與信任根驗收](runs/20261204T061700Z-manifest-signature/README.md)
    - [部署前狀態](runs/20261204T061700Z-manifest-signature/status_before.txt)
    - [部署後狀態](runs/20261204T061700Z-manifest-signature/status_after.txt)
    - [公鑰雜湊](runs/20261204T061700Z-manifest-signature/local_public_sha256.txt)
- [Release manifest 與部署驗收](runs/20261203T233439Z-release-manifest/README.md)
  - [部署輸出](runs/20261203T233439Z-release-manifest/deploy.txt)
  - [略過與 --force](runs/20261203T233439Z-release-manifest/deploy_force.txt)
- [批次 status／deploy 驗收](runs/20261203T234437Z-batch-operations/README.md)
  - [部署輸出](runs/20261203T234437Z-batch-operations/deploy_all.txt)
  - [略過](runs/20261203T234437Z-batch-operations/deploy_skip.txt)
- [worker 封裝批次（含 version.json）](runs/20261203T114400Z-worker-bundle/payload/version.json)
- [單節點 smoke 輸出](runs/20261203T111641Z-single-node-success-dca792bd/result.txt)
- [串流運鏡與編碼批次](runs/openbuildnet-clip-20261203/acceptance.json)
  - [Arch S20 成片](runs/openbuildnet-clip-20261203/render1-arch/clip.mp4)
  - [Windows Docker S20 成片](runs/openbuildnet-clip-20261203/render1-windows-docker/clip.mp4)
  - [Arch 成片報告](runs/openbuildnet-clip-20261203/render1-arch/clip.json)
  - [Arch 品質報告](runs/openbuildnet-clip-20261203/render1-arch/sequence.json)
- [序列 QA 遷入索引](runs/openbuildnet-qa-sequence-20261203/migration.json)
- [影格 QA 退出碼 1 驗收索引](runs/openbuildnet-qa-frame-6g1zd4b0/migration.json)
- [其他影格驗收批次一](runs/openbuildnet-qa-frame-_wejyrs8/migration.json)
- [其他影格驗收批次二](runs/openbuildnet-qa-frame-krjebtbi/migration.json)

上述入口是本機成果，新的 Git checkout 不會自動帶入影片。

## 存放規則

三支 `examples/accept_*.py` 驗收腳本預設建立 `runs/<UTC時間>-<類型>/`，啟動時印出絕對路徑。
`Testing/integration/Test-SingleNodeDocker.ps1` 預設把 `input.txt`、`build.log`、`result.txt` 寫到 `data/runs/<UTC>-single-node-<案例>-<id>/`；統一測試入口以 `-OutputRoot` 指向暫存目錄，結束後清除，不留在系統暫存。
`scripts/Send-ArchDevelopmentSnapshot.ps1` 每次上傳保留 `data/runs/<UTC>-worker-bundle/`，內含 `payload/`、`payload/version.json` 與上傳用的壓縮檔，供部署後比對版本及日後回滾。
`scripts/macos_probe.py` 的 `data/runs/macos-probe/<task>/` 預設保留 30 個任務、總量 1 GiB；超過時清理最舊的 32 位 task ID 目錄。目前任務與近六小時內仍在執行的任務不會被刪；可用 `OPENBUILDNET_MACOS_PROBE_KEEP_RUNS`、`OPENBUILDNET_MACOS_PROBE_KEEP_BYTES` 調整。Mac 遠端 `~/OpenBuildNet/macos-probe/` 預設保留最新 5 個，可用 `OPENBUILDNET_MACOS_PROBE_KEEP_REMOTE` 調整。
`data/dashboard-token` 是 LAN 存取的共享密鑰，首次以非 loopback 位址啟動 dashboard 時自動產生，由 Git 忽略；刪除後下次啟動會換新。也可在 loopback 的「設備監控 → LAN 存取」面板重新產生，舊 cookie 立即失效。token 檔在重啟間保留；平板 cookie 保留 365 天，cookie 遺失時可開 `/login` 重新輸入 token。

`data/logs/dashboard-audit-<port>.ndjson` 是 dashboard 的安全事件紀錄，由 Git 忽略；各 dashboard 實例依連接埠分開。只記登入成功／失敗、未授權 API、Host／Origin 拒絕、token 輪替與維護切換；不記 token、cookie、query string 或 request body。單檔 1 MiB，保留 `.1` 到 `.5` 五份備份。

`data/peer-maintenance.json` 是 Web 維護切換的 runtime override，由 Git 忽略。它對同一節點的優先序高於 `config/dashboard.toml` 的 `[maintenance]`；刪除該檔後，下次啟動回到設定檔預設。
目錄名與 manifest 時間是 UTC（`Z`／`+00:00`）；dashboard 與 CLI 顯示本地時間並標出 UTC 偏移。Windows 檔案總管的修改時間是本地時間，與目錄名可能相差一天；排序與追溯以 UTC 名稱和 manifest 為準。
qa.frame 可用 `--output` 指定新目錄；qa.sequence 與 clip 保留可選的最後一個輸出目錄參數。
明確指定的驗收目錄必須不存在，不會清空或覆寫舊批次。

`openbuildnet_peer.py submit/invoke` 未指定 `--output` 時，也將下載結果放在此處；
有指定時沿用使用者選擇，目錄須先存在。每次下載使用獨立子目錄。
本機 runner 的內部任務狀態目前仍使用原有 LOCALAPPDATA/Home 路徑，避免改動接單鎖、
資源帳務與 show 查詢；clip 驗收另外把日誌、封裝、成片與報告完整保存到批次目錄。

## 既有資料遷入

2026-12-03 將五批系統暫存成果複製到 runs，逐檔比對 SHA-256，原目錄及原檔均保留。
每批 migration.json 記錄來源、各檔大小／雜湊與結果索引。
Windows Docker 的原始日誌及 bundle 若位於 runner 狀態目錄，也另複製到案例的 retained/。

原始 result.json 保持位元組不變，可能包含舊絕對路徑；同目錄新增 result.local.json 指向本專案內的副本。
遷入批次請由 migration.json 的 results 讀取 result.local.json，避免繼續依賴舊暫存位置。
未來移動整個專案時仍需重新定位絕對路徑；dashboard 已提供唯讀任務索引，通用可攜式結果索引尚未實作。
