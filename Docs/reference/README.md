# 參考文件

| 內容 | 來源 | 維護方式 |
| --- | --- | --- |
| [Python API 參考](api/index.html) | `scripts/*.py` 的 docstring 與型別註解 | 由 `python scripts/render_reference_docs.py` 生成，不要手改。 |
| [前端模組參考](web/index.html) | `web/js/*.js` 的 JSDoc 與 `web/js/types.d.ts` | 由 TypeDoc 生成，不要手改；`Testing/ui` 的 Node 測試工具不在這個範圍。 |
| [worker 診斷](worker-diagnostics.md) | CLI 操作流程與實測輸出 | 手寫，只描述操作步驟；欄位語意以 API 參考的 `DiagnosticsReply`、`WorkerVersion`、`PeerStatus` 與 `StatusSnapshot` 為準。 |
| [worker 派工歷史](worker-history.md) | `history` 操作與帳本邊界 | 手寫操作與限制；欄位語意以 API 參考的 `HistoryReply`、`HistoryItem` 為準。 |

## 重新生成 API 參考

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements-docs.txt
python scripts/render_reference_docs.py
```

`Docs/reference/api` 是生成產物，已在 `.gitattributes` 標記為 generated。修改 `scripts` 的 docstring、函式簽名或 `PeerStatus` 欄位後必須重新生成並一併提交；VS Code 可執行工作 **OpenBuildNet: Build API reference**，效果與上面的指令相同。

`python scripts/render_reference_docs.py --check` 只重新渲染並比對已提交內容，不會寫入。`Testing/unit/test_reference_docs.py` 會執行這個檢查，未重新生成時測試失敗並列出差異檔案。

## 重新生成前端模組參考

```powershell
npm ci
npm run docs:web
npm run docs:web:check
```

TypeDoc 版本固定在根目錄 `package.json`；`node_modules` 不進 Git。請用 `npm ci` 依 `package-lock.json` 安裝，避免抓到舊版 TypeDoc。`preinstall` 會拒絕被 `npm audit fix --force` 改寫的版本：目前 TypeDoc 0.28.20 是 npm 上的最新版，`npm audit` 對其 minimatch 的建議是降級到 0.23.25，**不要套用**；這只影響開發期文件工具，不是執行期依賴。`Testing/unit/test_web_reference_docs.py` 會在已安裝 TypeDoc 時執行 `docs:web:check`，未重新生成時失敗；尚未 `npm ci` 的環境會跳過這項檢查。修改 `web/js` 的 JSDoc、匯出或 `types.d.ts` 後必須重新生成並一併提交。VS Code 可執行 **OpenBuildNet: Build Web reference**。

## 分工原則

- 可從程式推導的內容（欄位、型別、參數、回傳與例外）放在 docstring，由 pdoc 生成。
- 只保留無法從程式推導的內容為手寫文件：操作步驟、實測結果、已知限制與驗收邊界。
- 手寫文件不要複述欄位清單，改為連結 API 參考，避免兩份內容各自漂移。
