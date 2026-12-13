# 開發文件導覽

依目前要做的工作選擇入口，教程以「改哪裡、為什麼、怎麼驗證」串起程式與測試。

| 目的 | 文件 |
| --- | --- |
| 建立 Python／Docker 環境、選擇 VS Code 解譯器 | [開發手冊](../Development.md) |
| 從第一個改動認識執行流程 | [開發教程](tutorial/README.md) |
| 搬移檔案、補暫存與查看重新命名 | [Git 檔案搬移指南](git-file-moves.md) |
| 執行單元與整合測試、使用 pytest | [Testing 說明](../../Testing/README.md) |
| Windows → Arch 上傳、SSH 與接收端更新 | [遠端節點指南](../WindowsArchSSH.md) |
| 修改資源量測、配額與監看排程 | [Worker 資源規格](../WorkerResources.md) |
| 從 CLI 判讀名額、停接原因及清理狀態 | [Worker 診斷參考](../reference/worker-diagnostics.md) |
| 查 worker 的派工歷史與用量摘要 | [Worker 派工歷史](../reference/worker-history.md) |
| 查模組 API、型別與欄位（由 docstring 生成） | [參考文件](../reference/README.md) |
| 啟動本機唯讀觀測台、用 VS Code 除錯 | [開發手冊｜本機觀測台](../Development.md#本機觀測台) |
| 盤點 Web 前端結構、行長與重構順序 | [Web 可讀性盤點](web-maintainability.md) |
| 啟動 changelogkit 文件站與 API 參考 | [開發手冊｜文件站](../Development.md#文件站) |
| 修改服務描述、授權與協商 | [服務契約](../ServiceContract.md)、[請求契約](../RequestContract.md) |

新功能先確認對應規格與實作入口，在 Testing 補上可重現的驗收，再更新操作文件及 ChangeHistory。註釋以中文說明責任與原因，保留英文識別字和技術術語。可從程式推導的欄位與參數寫進 docstring，執行 `python scripts/render_reference_docs.py` 生成 API 參考；手寫文件只保留操作流程與實測結果。
