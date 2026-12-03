# qa.sequence：單檔序列檢查

契約來源為製作端 `H:/BeyondTrainingData/Studio/Tools/qa/CONTRACT.md` v0.2。
`examples/qa_sequence_worker.py` 只依賴 Pillow，透過既有文字快照傳入一個 WebP 或 GIF 的 base64。
不接收 MP4 或影格資料夾；媒體轉換與編碼另行驗收。

## 輸入及判定

快照包含 `qa.py`（worker 原始碼）、`sequence.webp.b64` 或 `sequence.gif.b64`、`source.sha256`，
以及 `qa.json`。後者格式為 `{"qa":{"expect":{"width":512,"height":288,"frames":14,"max_diff":40}}}`。
沿用 qa.frame 的轉接方式，qa.json 承載規格；目前 peer 並不自動轉換 task 頂層 qa 欄位。
命令為 `["python3", "qa.py"]`，產物為 `sequence.json`，建議時限 60 秒。

必須提供預期尺寸、幀數及差值門檻。SHA-256 先核對，再解碼；依序檢查尺寸、幀數、相鄰幀 RGB
平均絕對差、灰階標準差小於 3 的空白幀，以及首幀四邊黑邊。
幀索引從 0 起算。差值先四捨五入至兩位，再計算平均值，與製作端 fixture 相同。

黑邊沿用製作端灰階 <= 16 的暗色門檻，但完整檢查每列／行，不使用稀疏取樣。
四邊各自量測；全黑影格可能同時回報上下整個高度。任何一邊超過 4 px 即列入 errors。
跳幀與空白幀目前列為診斷，不單獨導致非零退出；需要更嚴格的品質政策時應先更新共同契約。

errors 非空時退出 1，仍保存 UTF-8 無 BOM 的報告；成功退出 0。另附實際來源 sha256。
損壞檔案可能只有部分統計；無法比較的不同尺寸幀對使用 null，不能當作差值 0。
限制每幀 1,000,000 像素、最多 300 幀，以控制現有 128 MiB 容器的負載；
這是 worker 的接收限制，不表示此上限的全部素材都已通過記憶體實測。解碼器內部仍可能持有其他緩衝。

## 重現

先安裝 `Testing/requirements.txt` 的 Pillow 依賴，準備一個尚未用過的輸出目錄：

```powershell
.venv/Scripts/python.exe -B examples/accept_qa_sequence.py build-arch H:/BeyondTrainingData/EXP-01/Outputs/Video/S01/S01_svd_512x288_14f.webp H:/BeyondTrainingData/Studio/Tools/qa/fixtures/S01_svd_512x288_14f.json <輸出目錄>
```

驗收腳本保留 task、下載的 result/report，以及 acceptance.json 的逐案結果與端到端耗時。
遇到已存在的同名驗收檔會停止，不覆寫既有資料。

## 2026-12-03 Windows → Arch 實機驗收

使用既有 Pillow 映像與上一輪已部署的失敗報告回收 runner，沒有增加容器配額。

| 案例 | 任務 ID | 退出碼 | CLI 送件至報告核對秒數 |
| --- | --- | --- | --- |
| S01 真實 WebP | a9e34dd9c62c4729929d84ee52de6c0e | 0 | 1.722 |
| 尺寸不符 | 38efbf5ee04144c3b5668c298b5f7350 | 1 | 1.769 |
| 幀數不符 | c8021cbe45bf4edd8872a4cbf5dba501 | 1 | 1.713 |
| 損壞檔案 | 52247cb31761432392f165ff3775b13a | 1 | 1.688 |
| 雜湊不符 | 315725b9d7174d6fae4c768b5b2b8633 | 1 | 1.621 |
| 首幀頂部 5 px 黑邊 | 0ef3cd66e3fb415cbd1306e7fb0145af | 1 | 1.696 |
| GIF 跳幀診斷 | 63c352e5928846d397d31f435eadbc8c | 0 | 1.653 |

七筆報告皆由 Windows 取回並核對退出碼、狀態、errors 與實際來源雜湊。
S01 為 14 幀、512×288，平均差 15.38、最大差 36.53，13 筆逐幀差值與製作端 fixture 完全一致。
黑邊案例量測 top=5；GIF 差值 10 超過門檻 9，正確列出 from=0、to=1。
結果已複製並核對到專案 `data/runs/openbuildnet-qa-sequence-20261203`，原暫存資料保留；
上述時間來自該次工具輸出，當次腳本尚未加入 acceptance.json 保存功能。

本機單元測試另驗證 4 px 黑邊邊界、純色空白幀、非法參數及容量限制。
驗收腳本的輸出目錄可省略，預設在專案 data/runs 建立新批次；既有資料與遷入索引見[成果入口](../../data/README.md)。
目前只有單次端到端耗時，未拆分傳輸／解碼時間，也未與 Windows 本機同流程比較，不能據此認定遠端更划算。
