# 開發工具能力服務化：第一輪盤點

目標是讓 iPad 成為開發調度端，並獨立研究它可供應的本地工具能力。OCR 僅保留為原生能力與報告匯出的實機樣本，不再擴充成主要產品。

## 本輪可證明的範圍

- Windows 已安裝 Swift 6.4.3，目標為 x86_64-unknown-windows-msvc；Clang 21.1.6 可查詢版本。
- Windows Swift 在受限執行環境查詢版本退出 -1073741790，沙箱外查詢成功。不能把此現象直接判為工具鏈損壞。
- SourceKit-LSP 執行檔存在且可啟動解析參數，但該版本不接受 --version。尚未驗證 initialize、索引或補全。
- Arch 本輪 SSH 未連通（banner exchange / Connection refused），工具鏈狀態未知；不推論為未安裝。
- 現有 docker/dev 映像只安裝 Pillow 與 ffmpeg，不能將 Windows 主機上的 Swift 誤當成 worker 容器能力。
- 最小無外部依賴 Swift package 放在 examples/swift-build-probe；Windows 原生 build 已成功，test 結果另見該範例 README。

以上是本機原生工具驗證，不是 OpenBuildNet 遠端 build.runner 驗收，也不證明能建構 iOS App。

## 接入順序

1. 固定最小 Swift package，完成 build、test 與刻意失敗案例的退出碼／診斷保存。
2. 選擇可用節點及隔離執行環境，將工具鏈版本、目標平台、SDK、資源需求與輸入快照納入現有 build.runner 契約。不得直接繞過 worker 隔離在主機執行任意遠端命令。
3. 驗證提交端取得建構日誌、測試個案與產物，並在 dashboard 區分編譯失敗、測試失敗與傳輸失敗。
4. 語言服務另建工作階段：LSP initialize、文件版本同步、補全、診斷、取消、斷線重連、工作區隔離與租期。LSP 不適合偽裝成每次重新啟動的單筆 build 任務。
5. iPad 本地工具鏈供應為目前研究主線；遠端客戶端可另做，但不能以遠端建構成功替代。

## iPad 本地工具能力的研究門檻

Playgrounds 能編譯 App，只證明 Playgrounds 的開發流程可用；不代表第三方 App 能呼叫其內部 Swift 編譯器。下一步需確認可嵌入工具的公開介面、編譯器與目標 runtime、程序／動態程式碼限制、記憶體及生命週期，再選最小本地編譯案例。尚未選定可在 iPad 提供的編譯器或 LSP runtime。

本輪不下載 SDK、不安裝 Arch 工具鏈、不變更 worker 接單政策，亦不宣告 iPad build/test 能力已存在。

## 2026-12-09：Swift Build 的 iPad 執行入口查證

本次檢視上游 main 的公開原始碼，尚未固定 commit 或在 Apple SDK 編譯。下列是來源層證據，不是 iPad 執行驗收。

| 證據 | 可推論範圍 | 不可推論範圍 |
| --- | --- | --- |
| Package.swift 宣告 iOS 18，提供 SwiftBuild 與 SWBBuildService library | 存在 iOS 目標與可嵌入的程式庫結構 | 不代表把套件加入 Playgrounds 就一定能完成建構 |
| SWBBuildService 的公開非同步初始化、checkAlive、close | 可設計服務啟動與 ping／關閉探針 | ping 不執行 Swift 編譯，也不驗證 SDK |
| SWBBuildServiceConnectionMode 有 inProcess 與 inProcessStatic；Apple embedded 預設 inProcess | 可研究 App 內執行建構服務，無須先啟動獨立服務程序 | 不能藉此取得 Playgrounds 私有服務或內部編譯器 |
| SWBUtil/Process.swift 在缺少 Foundation.NSTask 的 Darwin 路徑，run 拋出 Process spawning is unavailable | 普通啟動子程序的工具執行方式在此路徑不可用 | 不能據此斷言所有程序內編譯或自訂執行方式都不可能 |
| BuildService 初始化 Core 接受 developerPath 與 resourceSearchPaths | 工具鏈／SDK／資源定位是獨立必要條件 | 不會自動繼承 Playgrounds 的開發環境 |

### iPad Build Service 實機驗收

2026-12-13，build-macos 任務 `6e746afbb735415287f4f551e1c90776` 以 SwiftPM 交叉編譯[獨立探針](../../examples/ipad-build-service/README.md)。使用者回傳的 [iPadOS 27.3 實機報告](../../examples/ipad-build-service/evidence/8DB5F0CE-508D-48F6-AD4B-FE27DE30E1FD.json) 顯示 inProcessStatic 初始化、checkAlive、close 全部完成，單次全程 74.95 ms。報告中的上游修訂與 MacProbe.resolved 一致。此路徑未使用 Playgrounds 建構。

[V2.2 實機報告](../../examples/ipad-build-service/evidence/187FBB10-8B4D-44D4-8399-E4A5EFB7DFB7.json) 已確認測試描述檔能讓服務建立工作階段、回傳三項清單及正常關閉。僅見 none SDK 和測試工具鏈。

[V3 實機報告](../../examples/ipad-build-service/evidence/6E86140A-660C-4652-94CC-F8577218F294.json) 確認 Swift Build 在 iPad 上能載入合成 PIF、解析 App 和 CoreTests 對 Core 的明確相依，並拒絕缺失 Core 定義的 PIF。尚未驗證直接載入既有 Xcode 或 SwiftPM 專案、產生完整建構計畫、編譯或執行測試。

後續必須逐級通過：

1. 工具鏈與 SDK 能定位，且確實可由自己的 App 使用。
2. 接收最小 Swift 原始碼，取得實際編譯產物；另送語法錯誤案例，核對編譯診斷。
3. 區分預先編入 App 的測試、動態收到原始碼後編譯執行的測試、以及 XCTest／Swift Testing runner；分別驗證，不互相替代。
4. 前述本地能力成立後，才封裝網路任務接收、授權、取消、日誌及產物回傳。

目前判定：程序內建構服務入口有公開原始碼依據；第三方 iPad App 的完整 Swift 編譯／測試供應能力仍未驗證。無需先做 HTTP server 或另一輪 OCR UI。

### 官方來源

- [Package.swift](https://github.com/swiftlang/swift-build/blob/main/Package.swift)
- [SWBBuildService](https://github.com/swiftlang/swift-build/blob/main/Sources/SwiftBuild/SWBBuildService.swift)
- [服務連線與程序內模式](https://github.com/swiftlang/swift-build/blob/main/Sources/SwiftBuild/SWBBuildServiceConnection.swift)
- [Process 的平台限制](https://github.com/swiftlang/swift-build/blob/main/Sources/SWBUtil/Process.swift)
- [BuildService 的 Core 初始化](https://github.com/swiftlang/swift-build/blob/main/Sources/SWBBuildService/BuildService.swift)
