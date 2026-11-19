# 新增一個 worker 診斷欄位

這份練習以新增 worker_name 為例，讓診斷回覆提供可讀的機器名稱。以下片段供開發者自行套用，尚未把這個範例欄位加入執行程式。

## 修改責任

worker_name 用於顯示，授權判定繼續依服務契約的 node_id 與 SSH 綁定身分。回覆位置選在 scripts/openbuildnet_peer.py 的 _receive 診斷分支，單元測試放在 Testing/unit/test_peer_resources.py。

## 修改程式

在模組匯入區加入 socket，再於 operation 等於 diagnostics 的分支加入欄位。

```python
import socket

# 放在既有的 diagnostics 分支內，沿用目前的 response。
response["worker_name"] = socket.gethostname()
```

既有的 capabilities 與 submit 各自依原操作流程處理。

## 補回歸測試

在 ResourceMonitoringTests 類別加入案例。既有檔案已匯入 TemporaryDirectory 所在模組、Path、patch 與 SimpleNamespace，可沿用。

```python
def test_diagnostics_worker_name(self):
    """確認診斷回覆使用目前節點名稱，並保留既有平台欄位。"""
    with (
        tempfile.TemporaryDirectory() as temporary,
        patch.object(peer.openbuildnet, "STATE", Path(temporary)),
        patch.object(peer.openbuildnet, "docker", return_value=SimpleNamespace(stdout="linux/amd64")),
        patch.object(peer, "_measure_resources", return_value=None),
        patch.object(peer.socket, "gethostname", return_value="tutorial-worker"),
    ):
        reply = peer._receive({"operation": "diagnostics"})
    self.assertEqual(reply["worker_name"], "tutorial-worker")
    self.assertEqual(reply["platform"], "linux/amd64")
```

測試透過固定機器名稱與模擬資源來源判定回覆內容。

## 驗證與文件

```powershell
.venv/Scripts/python.exe -B -m pytest Testing/unit/test_peer_resources.py -q
.venv/Scripts/python.exe -B Testing/run_tests.py --suite unit
git diff --check
git diff -- scripts/openbuildnet_peer.py Testing/unit/test_peer_resources.py
```

在[開發手冊](../../Development.md)的 worker 診斷段落補上欄位用途，並於 ChangeHistory 記錄實際完成的改動與驗證。若要傳到 Arch 測試，依[遠端指南](../../WindowsArchSSH.md)上傳新快照，在遠端專案環境跑統一入口，再按接收端更新流程部署。

完成時能指出欄位由何處產生、哪些操作會回傳它、測試如何固定來源，以及遠端應更新哪份接收程式。
