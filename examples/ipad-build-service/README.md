# iPad Swift Build 程序內服務探針

## CLocalBuild 實驗

使用者回報 APlain 正常、BContext 失敗，B 的完整診斷尚未取得。C 將固定版 Swift Build 放入 Vendor/swift-build，以本地 package 連結。僅將其 Package.swift 的靜態連結、本地相依、llbuild framework 三個開關固定為未設定時的 false。上游授權與原始碼保留，間接相依仍需連網，亦可能再讀取 Context。

從 repo 根目錄將 [固定修訂 ZIP](https://codeload.github.com/swiftlang/swift-build/zip/f7dc84bb5464a9bf7e8438f55d92c35a7228f330) 存為 data/runs/ipad-build-service/swift-build-f7dc84bb.zip，再執行 `python examples/ipad-build-service/package_local.py`。保留舊包，輸出不可覆寫。解壓 CLocalBuild.swiftpm.zip，開啟 CLocalBuild.swiftpm。依序記錄本地 package 是否獲接受、間接相依解析、編譯連結與 ping。若失敗，保留第一條錯誤及所屬套件。尚未在 iPad 驗證。

## 2026-12-13 載入失敗的對照測試

固定 revision 的 App 已能開啟編輯器，但載入時出現 PackageDescription/Context.swift:19 的 Could not decode ContextModel parameter。尚無服務初始化或 ping 證據。上游 swift-build manifest 使用 Context.environment，尚不能從截圖指認是哪個套件觸發。

執行 `python examples/ipad-build-service/package_controls.py` 產生兩個無外部相依的 ZIP，位置與原探針相同。先開 APlain，再開 BContext。兩者沿用原 App 的 tools 6.2 與 iOS 18，B 在 manifest 讀取 Context.environment.isEmpty，不輸出環境內容。以按下執行後看到各自的 App 已啟動畫面為準。

- A 失敗時先排查基礎 App 格式與工具版本。
- A 成功而 B 重現同一錯誤，表示單獨讀取 Context 就能觸發問題。
- 兩者都成功，下一步隔離外部相依的 manifest 執行環境。根專案和外部相依可能經過不同的載入流程。

狀態：呼叫簽名已對照固定上游原始碼；尚未解析相依、以 Apple SDK 編譯或在 iPad 執行。這不是可以直接替換 OCR 檔案就執行的無相依 App。

## iPad 實測更新與優先入口

2026-12-13 加入套件畫面顯示「套件沒有版本標籤」。官方遠端有 308 個 Git 標籤，本次查無符合 v?主版.次版.修訂 格式的標籤。以下手動加入方式在這台 iPad 已受阻。

從專案根目錄執行 `python examples/ipad-build-service/package_playground.py`，將 `data/runs/ipad-build-service/BuildServiceProbe.swiftpm.zip` 送到 iPad，在「檔案」解壓後用 Swift Playground 開啟內層 .swiftpm。打包器拒絕覆寫既有 ZIP。App 專案已指定兩個產品與直接相依的 revision，首次開啟仍須連網解析套件。若遭拒，保留第一條錯誤，區分專案格式、修訂解析、工具版本、編譯及連結。此路徑尚未實機驗證。

## 第一關：套件能否加入並連結（原手動流程）

需要 iPadOS 18 以上及能處理 Swift tools 6.2 的工具鏈。iPadOS 版本不等於 Playgrounds 內的 Swift 編譯器版本。

在 iPad 的 Swift Playgrounds **另建 App**，保留原 App 入口，嘗試加入官方套件：

https://github.com/swiftlang/swift-build.git

本探針對照的 revision 為 `f7dc84bb5464a9bf7e8438f55d92c35a7228f330`。若 Playgrounds 套件介面無法指定 revision，請記錄其提供的版本選項，先不要用任意 main 取代。尚未確認 Playgrounds 能直接建構此套件的 C/C++ 與間接相依；「套件不相容」就是第一關的有效結果。

需連結兩個產品：`SwiftBuild`、`SWBBuildService`。成功加入後，才用 `Sources/IPadBuildServiceProbe/ContentView.swift` 替換新 App 的 ContentView。若報 No such module，先處理產品連結，不要刪掉 import 或改用 canImport 把未載入誤報為成功。

本資料夾的 Package.swift 是供支援本地 Swift package 的開發環境使用的明確相依定義，不是完整 .swiftpm App。若使用 Mac/Xcode，可將它作為本地 package 加入 iOS App，再由 App 的根 View 使用 `IPadBuildServiceProbe.ContentView()`。尚未執行此流程。

直接相依已固定 revision；上游仍有 branch 型間接相依。首次解析完成後必須保留實際 Package.resolved，才能重現相依版本。

## 第二關：在 iPad 執行

1. 保持 App 在前景，按「執行一次探針」。
2. 應依序看到 initializing、ping、ping_succeeded、closing、closed。
3. 分享 JSON 文字，另記 Playgrounds 版本、編譯器版本（若可取得）及相依解析紀錄。
4. 若卡在某階段，截取該階段；本版沒有強制中斷程序內服務的保證，也不會假報逾時後已清理。請停止 App 後再開啟，不要反覆啟動重疊服務。

成功只代表本 App 靜態連結的 Swift Build 服務可啟動、回應 ping 並關閉。沒有 Swift 原始碼輸入、編譯產物、SDK 探測或測試 runner，因此 compile_capability/test_capability 永遠標為 unverified。

編譯失敗時 App 尚未能執行，不會有 JSON；請保留第一個完整編譯錯誤，不必連續嘗試所有錯誤。

## 固定來源

- [服務入口](https://github.com/swiftlang/swift-build/blob/f7dc84bb5464a9bf7e8438f55d92c35a7228f330/Sources/SWBBuildService/BuildServiceEntryPoint.swift)
- [套件定義](https://github.com/swiftlang/swift-build/blob/f7dc84bb5464a9bf7e8438f55d92c35a7228f330/Package.swift)

未啟用私有 API、未連接 Playgrounds 內部服務、未複製 Apple SDK。上游套件仍需由具備支援的環境下載與建構。

## Windows 派工到 build-macos

在專案根目錄執行，需已驗證主機金鑰且能免互動登入 SSH 別名 `build-macos`。
這是專用的一次性 SSH worker，未接入通用佇列或 Dashboard。
Mac 需有腳本指定的 Xcode 26.6 RC，使用內建 SDK 26.5，不修改全域 xcode-select。
首次建構需連線取得 MacProbe.resolved 內的相依套件。

```powershell
python scripts/macos_probe.py --control
python scripts/macos_probe.py
```

第一條只建構 APlain，畫面顯示 App 已啟動。第二條使用 MacProbeManifest.swift
建立 SwiftPM executable，直接交叉編譯 Swift Build 與探針，略過 Playground manifest。
兩者都以 arm64 iOS 18 為目標，封裝為 iPad 用的未簽名 IPA。
若已有 LibraryProbe 試編任務，可加 `--reuse-library <任務 UUID>` 共用該任務的
SwiftPM .build 快取，SwiftPM 會更新快取。預設每筆任務獨立。

Mac 保留 `~/OpenBuildNet/macos-probe/<任務 ID>/`。Windows 在
`data/runs/macos-probe/<任務 ID>/` 保留 input.zip、build.log、result.json，
成功時另有經 SHA-256 核對的 IPA。側載前需要重新簽名。
每次建構前後會清理最舊的 task ID 目錄；預設最多保留 30 個任務、總量 1 GiB，
只處理 32 位十六進位 task ID，目前任務與近六小時內仍在執行的任務不會被刪。
可用 `OPENBUILDNET_MACOS_PROBE_KEEP_RUNS` 與
`OPENBUILDNET_MACOS_PROBE_KEEP_BYTES` 調整上限（bytes）。
Mac 遠端 `~/OpenBuildNet/macos-probe/` 也在建構前後清理，預設保留最新 5 個任務；
可用 `OPENBUILDNET_MACOS_PROBE_KEEP_REMOTE` 調整，`--reuse-library` 指定的任務會保留。
安裝後執行一次探針，檢查報告中 ping_succeeded 和 closed 事件。
此步僅驗證程式內服務的啟動、通訊及關閉，iPad 本機編譯與測試能力仍待另外驗收。

## V2 工作階段與清單探針

[V2.2 實機報告](evidence/187FBB10-8B4D-44D4-8399-E4A5EFB7DFB7.json) 已遮蔽 App 容器 UUID。iPadOS 27.3 (24C65) 在 metadata_only 模式完成工作階段建立、三項查詢與關閉，單次全程 430.81 ms，無診斷。唯一工具鏈是測試描述檔。固定修訂的 SWBUniversalPlatform/BareMetal.swift 第 42–66 行將 none 登錄為版本 0.0.0 的 SDK，架構清單為空。八個平台名稱只代表登錄結果，不能據此派送編譯工作。

[V2.1 空目錄實測](evidence/401BC7CD-ABC3-43EB-B857-B864839B7E4C.json) 已通過路徑定位，建立工作階段時載入 0 個工具鏈，缺少預設工具鏈。尚未進入清單查詢。

V2.2 使用同一個 --v2 選項，預設「僅描述檔」模式在空目錄內新增 Toolchains/OpenBuildNet.xctoolchain/Info.plist，識別碼為 org.openbuildnet.probe.metadata，別名為 default。這是測試資料。fixture_id_in_dump 僅表示回覆文字是否含此識別碼。先保存此次報告，再按需切換「空目錄」或「自動」對照。各次執行會重設畫面上的報告。

[V2 實機報告](evidence/B895199D-E8DB-46B9-85F7-5E746D033172.json) 顯示 ping 成功，但沒有擴充提供預設 Developer 目錄，工作階段建立失敗。inventory 為空代表查詢尚未執行。

V2.1 沿用 v2 schema 和 --v2，新增 probe_version 與 developer_path_mode。預設開啟時將 App 快取內本次新建的空 Developer 目錄傳給 createSession。關閉時重現 V2 的自動選擇路徑。先比較兩次的 failed_stage 和 diagnostics，再檢查 session_state 與 inventory。空目錄只用於隔離路徑選擇問題，不提供 SDK 或工具鏈。

使用 `python scripts/macos_probe.py --v2`。省略 --v2 仍建構 V1。
兩版共用 Bundle ID，側載後請確認標題結尾為 V2。
執行一次後分享完整 JSON，即使建立工作階段失敗也請保留 diagnostics、failed_stage 和 error。

- session_state 為 closed 且事件包含 session_created、session_closed、closed，表示兩層關閉完成。
- inventory 的 platforms、sdks、toolchains 分別保存 Swift Build 的回覆。received 表示有文字，
  empty 表示空回覆，failed 表示收到錯誤。未執行的查詢沒有對應欄位。
- status 表示探針流程結果。即使成功也要逐項閱讀 output，不能據此宣告編譯器或 SDK 可用。

## V3 工作區和相依圖

[V3 實機報告](evidence/6E86140A-660C-4652-94CC-F8577218F294.json) 已遮蔽 App 容器 UUID。iPadOS 27.3 (24C65) 單次探針全程 492.17 ms。三個目標和兩條相依均符合預期。反例在載入 PIF 時明確指出缺少 TARGET-Core@v11_negative，工作階段與服務均已關閉。

執行 `python scripts/macos_probe.py --v3`。沿用 V2.2 僅描述檔模式，無外部建構工具。側載後確認標題為 V3，執行一次並分享完整 JSON。使用同一 Bundle ID，可能取代已安裝的舊版。

- 正例使用記憶體內的 PIF，建立三個 aggregate 目標。workspace.targets 必須包含 App、Core 和 CoreTests。workspace.actual 必須由 Swift Build 回傳 App → Core、CoreTests → Core，Core 無相依。停用隱式相依。
- 反例改用獨立物件簽章，保留專案的 Core 物件引用及兩條相依，省略 Core 定義。只有服務拒絕載入且診斷包含 TARGET-Core@v11_negative 和 missing 才判定通過。這是 PIF 引用完整性測試。
- 核對 workspace.positive 和 workspace.negative 均為 passed、session_state 為 closed，最後事件為 closed。若失敗請保留 workspace.failed_stage、error、negative_error 及完整事件。
- CoreTests 只是目標名稱。未產生完整建構計畫、編譯程式或執行測試。

## V4 目標選擇與相依閉包

[V4 實機報告](evidence/1CF5419D-B8BE-478F-9901-3D42DE3FA15F.json) 已遮蔽 App 容器 UUID。iPadOS 27.3 (24C65) 單次探針全程 445.59 ms，三組查詢、相依圖和缺失 Core 反例均通過。All 回傳 Core、App、CoreTests，後兩者之間沒有相依邊，轉換派工需求時應保留此獨立性。

執行 `python scripts/macos_probe.py --v4`。V3 與 V4 共用 V3 目錄的畫面和 PIF，派工腳本只放入所選版本的 ProbeVariant.swift。V4 在移除 Core 之前使用 computeDependencyClosure 執行三次查詢，停用隱式相依，沿用 Debug 設定。

| workspace.selections 的 case | requested | actual 驗收條件 |
|---|---|---|
| App | App | Core、App |
| CoreTests | CoreTests | Core、CoreTests |
| All | App、CoreTests、Core | Core 在前，App 和 CoreTests 各一次，兩者順序不限 |

actual 保留 Swift Build 原始順序。三筆 status 須為 passed，V3 正反例也要通過且工作階段已關閉。此順序僅代表相依閉包的回傳順序，尚未產生編譯命令、派工或執行測試。使用與 V3 相同的 Bundle ID，側載前請保留先前的報告。

本機判定邏輯可使用 swiftc 一起編譯 V4/SelectionCheck.swift 與 Checks/main.swift 後執行。這十項檢查使用固定輸入，iPad 上的實際查詢另行驗收。

## V5.0 離線需求轉換

在專案根目錄執行下列指令。預設印出 JSON，加上 `-o <新檔案>` 可保存至既有目錄。驗證失敗或檔案已存在時回傳 2。

```powershell
python scripts/ipad_build_plan.py examples/ipad-build-service/evidence/1CF5419D-B8BE-478F-9901-3D42DE3FA15F.json
python -m pytest -q Testing/unit/test_ipad_build_plan.py
```

`openbuildnet.ipad-build-intent.v1` 僅適用於 V4 的固定 Debug 合成工作區。source_sha256 計算傳入報告檔的原始位元組，方便追溯，未驗證發送者身分。alternatives 是三個獨立選項，使用時只選一個。requested 保留要求的目標，observed_order 保留裝置回傳順序，depends_on 記錄每個目標的直接前置項目。layers 從相依圖重新計算，層內順序不表示相依或資源可用性。

此輸出固定為 dispatchable=false，沒有原始碼、執行命令、節點或授權。轉換過程不連線、不送入佇列。

## V5.1 單一目標 LAN 預覽

執行 `python scripts/macos_probe.py --v51`。此版與舊版共用 Bundle ID，會沿用 V4 的本機 JSON 報告格式。側載後確認標題為 OpenBuildNet V5.1.3。配對碼用一次性驗證碼欄位輸入，編輯時可直接核對。按眼睛可切換顯示，點遮蔽內容可繼續編輯。App 離開作用中狀態時遮蔽，成功提交後清空配對碼。

工作區保存有效 IPv4 與連接埠，省略埠號時使用 18620。「執行紀錄」保留本輪分析事件及 JSON。「建置資訊」顯示 Mac 封裝時間、封裝前經過秒數、工具版本及建構任務 ID。

預設單次提交。若要在可信任 LAN 反覆驗證，在 Dashboard 選「開發模式 · 1 小時」後產生配對碼。新版 App 首次成功提交後，取得綁定來源 IP 的預覽憑證，期限自首次提交起算且不續期。切換目標或重新分析可沿用。變更目的位址、結束 App 或按忘記會清除本機憑證。Dashboard 撤銷配對、重新發碼、輪替權杖或服務重啟會使伺服器端憑證失效。舊版 App 仍為單次提交。工作階段僅限預覽，不提供任務執行權。

1. 在可信任的 LAN 上開啟 Windows Dashboard 的「建構預覽」，按「產生配對碼」。此頁需要既有 Dashboard 授權，服務須以 LAN 模式啟動。
2. iPad 執行探針，選擇 All，輸入 Windows 私有 IPv4 和連接埠及 16 位配對碼。只複製配對碼，勿貼上管理權杖。按「提交預覽」並允許區域網路存取。
3. Dashboard 按「重新整理」，或等待最多 15 秒。核對收據的 run ID 前八碼、目標和分層。All 第一層只有 Core，第二層為 App 和 CoreTests。單選時第二層只包含選中的目標。

HTTP 傳輸未加密。配對碼限此預覽入口，五分鐘內成功一次即失效，重新產生會取代前一組。若回覆中斷，先確認 Dashboard 收件紀錄，再視需要取得新碼重送。相同 run ID 和案例的相同需求沿用原收據。

提交使用 `POST /api/build-previews`、`X-Preview-Code` 和最多 4096 bytes 的 JSON，欄位為 schema、run_id、selection、depends_on。僅傳送所選案例及對應相依邊。伺服器依固定工作區重新驗證，無法藉此證明裝置身分。收據位於 `data/runs/ipad-previews/`，Dashboard 顯示最近 20 筆。預覽不執行命令、不選擇節點、不建立建構任務。

### 2026-12-13 V5.1.3 實機結果

使用者確認輸入與提交短效配對碼時不再提示儲存密碼；開發模式配對一次後，All 與 App 使用同一個 run ID `396A2A41-DBFF-4750-AC35-7CB000D59BD7` 完成提交，收據維持 `dispatchable=false`。撤銷配對後 CoreTests 被拒絕。

配對碼遮蔽／顯示切換、重開 App 後位址保留、分頁與建置資訊尚未留下獨立紀錄；工具鏈、SDK、編譯與測試仍維持未驗證。

## V6 SDK 與工具鏈探測

V6 只讀檢查 App sandbox 可見的 SDK、toolchain、編譯器與環境，不執行 `swiftc`、`xcrun` 或任何子程序，也不宣稱能編譯。

```powershell
python scripts/macos_probe.py --v6
```

報告新增 `toolchain`：

- `developer_path`、`app_container`：已用 `<APP_CONTAINER>` 遮蔽家目錄
- `environment`：只保留 `DEVELOPER_DIR`、`SDKROOT`、`TOOLCHAINS`、`PATH`、`HOME`、`TMPDIR`
- `candidates`：已知 Xcode／Developer／系統路徑的存在、可讀性與有限子項
- `found_sdks`、`found_toolchains`、`found_compilers`：有限深度掃描結果
- `limitation`：找不到可讀 SDK 或編譯器時明確標示

成功只代表「沙盒內可見能力已盤點」；`compile_capability`／`test_capability` 仍為 `unverified`。若沒有可用 SDK，下一步應記錄平台限制，而不是把 Playgrounds 的編譯能力當成第三方 App 能力。

實機報告 `928F7214-0751-4F5B-B471-F1DA4ECAC9CD` 已確認 sandbox 沒有可讀 SDK、真實 toolchain 或編譯器；V6 不進入編譯階段。Apple 授權與 App Review 邊界見[開發工具能力盤點](../../../Docs/UseCases/04-development-services.md#2026-12-13-v6-sdk-探測結果與-apple-限制)。新增的 redaction 會把 container 與 bundle UUID 改成 `<APP_CONTAINER>`／`<APP_BUNDLE>`；舊報告仍需手動遮蔽。

2026-12-13 Mac 建構任務 `a282c71be84245b8ae4996aa61d6c9fb` 已使用 redaction 修正後建構成功（exit 0），IPA SHA-256 為 `65fb88b4c2b6ddac020677af7baba609bf8f7bd6e8f528adec2e739eb8c98609`。先前 `928F7214-...` 實機結果已確認能力限制；待用新 IPA 重跑一次，取得不需手動遮蔽的 evidence。
