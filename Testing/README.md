# OpenBuildNet 測試

測試集中在此目錄。unit 使用模擬讀值與隔離狀態驗證授權、接單及監看邏輯；integration 實際執行 Docker，包含原有 PowerShell 基線案例。

## 開發環境

Windows 在 repo 根目錄執行以下命令，建立供編輯器與測試共用的環境。

```powershell
uv venv --python python .venv
uv pip install --python .venv/Scripts/python.exe -r Testing/requirements.txt
```

Arch 可使用 `python -m venv .venv`，再執行 `.venv/bin/python -m pip install -r Testing/requirements.txt`。各節點建立自己的環境。

VS Code 已設定從 .venv 尋找 Python 並由 pytest 探索 Testing。若此工作區先前已選過其他環境，按 Ctrl+Shift+P，執行 **Python: Select Interpreter**，選擇專案的 .venv。Windows 的路徑為 .venv/Scripts/python.exe，Arch 為 .venv/bin/python。接著重新整理 Testing 面板。[VS Code Python 環境設定](https://code.visualstudio.com/docs/python/settings-reference)

完整的首次安裝、未使用 uv 時的建立方式，以及 Pylance 匯入診斷排查見[開發環境指引](../Docs/Development.md#python-開發環境與-venv)。驗證套件路徑時需確認 sys.executable、jsonschema.__file__ 與 referencing.__file__ 都指向目前節點的專案 .venv。

## 統一入口

先建置 `openbuildnet-dev:v0.1` 並啟動 Docker，再執行全部測試。

```powershell
.venv/Scripts/python.exe -B Testing/run_tests.py
```

使用 `--suite unit` 只執行單元測試，使用 `--suite integration` 只執行容器整合測試。Linux 將指令中的 Python 路徑換成 .venv/bin/python。原本的 smoke 腳本仍可從 Testing/integration 個別執行，輸出保留在 `data/runs/`；統一入口在找到 pwsh 時執行其四個案例，改用暫存目錄並在結束後清除。

入口回傳 0 表示通過，1 表示測試失敗，2 表示依賴或 Docker 尚未就緒。缺少平台專屬功能時顯示略過，例如 Windows 的 inotify 案例，或未安裝 pwsh 的 PowerShell 基線案例。

## 瀏覽器 UI 檢查

設備監控頁的取樣狀態、倒數與診斷面板以 headless Chrome 檢查，需要 Node.js 與已安裝的 Chrome。這不是 pytest 的一部分，改動 `web/` 或 `/api/status` 後手動執行，證據寫到 `data/runs/<UTC>-dashboard-ui/` 並保留在本機。步驟見 [UI 檢查說明](ui/README.md)。

## pytest 與 unittest

同一批案例支援兩種探索方式。

```powershell
.venv/Scripts/python.exe -B -m pytest Testing -q
.venv/Scripts/python.exe -B -m unittest discover -s Testing -t .
```

pytest 只跑單元測試時可指定 Testing/unit。直接探索整合測試前，需先備妥 Docker 和開發映像。Python 案例及測試說明採中文描述，保留函式名稱、Args／Returns／Raises 及技術術語，方便對照原始介面。
