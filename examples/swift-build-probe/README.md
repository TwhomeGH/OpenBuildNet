# Swift build/test 工具鏈探針

無外部套件、無 Apple SDK 的最小 Swift package。它驗證一般 Swift 編譯與 XCTest，不驗證 iOS App、簽名、模擬器或語言補全。

從 repo 根目錄執行：

```powershell
swift build --package-path examples/swift-build-probe --scratch-path data/runs/swift-build-probe/windows --jobs 2
swift test --package-path examples/swift-build-probe --scratch-path data/runs/swift-build-probe/windows --jobs 2
```

## 本輪結果

2026-12-09（Asia/Taipei），Windows 原生 Swift 6.4.3：

- build 退出碼 0；工具回報建構耗時 5.19 秒。
- test 退出碼 0；兩個 XCTest 案例通過。測試命令的建構階段回報 31.85 秒，不能把測試案例耗時當成整個命令耗時。
- 最後另有 Swift Testing 的 0 tests 輸出，因範例使用 XCTest，不代表前面的兩個案例沒執行。
- 編譯測試時出現 WinSDK wchar_t 模組相容警告，工具嘗試恢復並完成測試；此警告保留為已知環境現象，不宣稱工具鏈完全無警告。
- 產物與快取留在 data/runs/swift-build-probe/windows；本輪輸出保存於對話工具紀錄，尚未建立自動報告收集器。

目前僅本機工具鏈驗證。Arch 連線、worker 映像、遠端傳輸、失敗案例、結構化測試報告與 LSP 補全仍待驗收。研究計畫見 [開發工具能力服務化](../../Docs/UseCases/04-development-services.md)。
