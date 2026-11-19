# 環境、測試與程式入口

完成這一篇後，能指出目前使用的 Python、測試入口與建構執行器，並知道修改哪個部分時先跑哪組測試。

## 確認工作目錄

在 repo 根目錄執行並記下結果。

```powershell
git rev-parse --show-toplevel
git branch --show-current
git rev-parse --short HEAD
git status --short
```

若有未提交變更，先辨識其用途與本次練習的範圍。

## 建立並選擇 .venv

依[開發環境指引](../../Development.md#python-開發環境與-venv)建立 .venv、安裝 Testing/requirements.txt，並在 VS Code 選擇這個環境。

```powershell
.venv/Scripts/python.exe -c "import sys, jsonschema, referencing; print(sys.executable); print(jsonschema.__file__); print(referencing.__file__)"
.venv/Scripts/python.exe -B Testing/run_tests.py --suite unit
```

解譯器與套件路徑應來自目前專案的 .venv。單元測試通過，或依平台能力明確略過。

## 跑整合測試

啟動 Docker Desktop 的 Linux 容器環境，再執行。

```powershell
docker build -t openbuildnet-dev:v0.1 docker/dev
.venv/Scripts/python.exe -B Testing/run_tests.py --suite integration
```

測試會驗證執行結果、超限、逾時與容器清理。找到 pwsh 時也會跑原有 PowerShell 基線案例。Linux 使用 .venv/bin/python，前置條件見 [Testing 說明](../../../Testing/README.md)。

## 找到實作位置

| 要修改的內容 | 主要入口 | 先驗證 |
| --- | --- | --- |
| 容器參數、日誌／產物收集、任務退出 | scripts/openbuildnet.py、scripts/bounded_process.py | Testing/integration |
| 診斷回覆、接單及監看排程 | scripts/openbuildnet_peer.py、scripts/worker_events.py | Testing/unit/test_peer_resources.py |
| 身分與本地授權紀錄、請求收據 | scripts/build_authorization.py、scripts/authorized_receiver.py | Testing/unit/test_build_authorization.py |
| 契約資料格式 | schemas、scripts/contract_validation.py | 契約範例與 validate_contract.py |
| 上傳開發版本 | scripts/Send-ArchDevelopmentSnapshot.ps1 | Arch 快照內的統一測試入口 |

接著閱讀[第一個診斷欄位改動](02-first-diagnostic-change.md)，將程式入口與回歸測試串起來。
