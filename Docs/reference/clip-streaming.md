# 串流運鏡、編碼與 QA 驗收

2026-12-03 使用製作端 `Studio/Tools/qa/CONTRACT.md` v0.2 的 S20 fixture 驗收。
運鏡沿用 `render_25d.py`：兩倍尺寸底圖、浮點取景窗、bicubic、smoothstep 緩入緩出。
改為 RGB pipe 逐幀送入 ffmpeg/libx264，解碼 QA 也走 RGB pipe，不落整段中間 PNG。

## 目前支援範圍

`examples/clip_worker.py` 提供小型 `clip.render25d` 和 `clip.encode` 轉接：

- `clip-spec.json`：type 與 clip 參數；encode 另有預期 frames。
- `media.b64`：render25d 使用 PNG；encode 使用單一 WebP 序列。
- `source.sha256`：完整來源雜湊，生成前核對。
- 任務快照附帶 clip_worker.py 與 qa_sequence_worker.py，命令為 `python3 clip_worker.py`。
- artifact 為 `bundle.json`，包含 clip、sequence 與 video_base64。驗收端取出 clip.json、sequence.json、clip.mp4，核對 MP4 的位元組 SHA-256。

這是現有單產物介面的封裝：沒有改成多產物協定。encode 以單檔 WebP 承載序列，
尚未直接支援製作端 input.frames 檔名清單；頂層 clip 欄位也須由轉接器放進 clip-spec.json。
報告包含契約欄位並新增來源 SHA-256 與 worker 秒數。

目前限制輸出像素不超過 640×360、偶數尺寸、2–120 幀、1–30 fps、縮放 1–4 倍、
取景中心在 0–1、PNG 輸入最多 1,000,000 像素、成片最多 4 MiB。限制屬於本實驗 worker，
不是通用媒體契約的限制，也未代表所有上限組合都實測通過。

## 資源與環境

Windows Docker 與 Arch 映像均已加入 ffmpeg 6.1.2；本機映像的 Pillow 11.2.1、Python 3.12.16。
延續 1 CPU、128 MiB RAM、16 MiB tmpfs、唯讀根目錄與非 root 使用者；編碼與解碼各限制一條 ffmpeg 執行緒。
本次素材在上述硬限制內完成，沒有量測 RAM、工作區或功耗峰值，不將設定上限當成實際用量。

沒有將既有產物或測試目錄清空。新增的媒體依賴會增加映像儲存成本；
目前仍沿用可變的 openbuildnet-dev:v0.1 開發標籤，正式能力發布還需固定依賴與映像識別。

## 成果

S20 三次／每端均通過：640×360、96 幀、24/1、4.0 秒；平均相鄰幀差 0.44、最大 0.72，
首幀四邊黑邊皆 0，無空白幀或跳幀旗標，符合製作端 fixture。
S01 WebP 編碼每端各一次：512×288、14 幀、6/1、2.333333 秒，解碼平均差 15.34。
成片跨端不以相同 SHA-256 作為品質條件，只核對各自報告與下載位元組一致。

| 案例 | Windows Docker 任務 | Arch 任務 |
| --- | --- | --- |
| S20 第一次 | 66a1d97d7f1448049eed043804934395 | 755ee80e26b24503b7ef3bca371f452a |
| S20 第二次 | 1af818d44fa44bb5ac6638753334e05d | 12a0abd4da4448e6ab1db225aab2240d |
| S20 第三次 | cba0a55a31d44f61b407fd2f498ed6ac | e2ab88c7394b4bcc81ccc77eb8f49962 |
| S01 encode | 961c6ff33010453ba4085b08a5969b3c | 8a4b5c9d9c624dc6a74793f706a2a445 |
| 奇數尺寸反例 | 194bd738e9e1433bba60443a5696edff | 0931d983284d4f738164c97f38e411cb |
| 雜湊反例 | 570ba1483cf04fda8260d6773853a55a | 6ce19a71e958432680b180d9fad76658 |

四筆反例均退出 1，仍可回收 bundle／clip 報告，不回傳 MP4。
本機回歸共 25 項，24 通過、1 因 Linux inotify 略過；包含既有 OOM、超時、工作區限制及失敗產物回收。
媒體專屬逾時／取消與黑邊失敗成片保留仍需另測，不因一般 runner 回歸通過就宣稱已驗收。

## 成本判斷

| 工作 | Windows Docker 端到端 | Arch 端到端 |
| --- | --- | --- |
| S20 三次 | 4.753／4.808／4.985 秒 | 7.934／7.648／7.332 秒 |
| S20 中位數 | 4.808 秒 | 7.648 秒 |
| S01 encode 一次 | 2.458 秒 | 3.028 秒 |

S20 worker 內部三次中位數：Windows Docker 3.039 秒，Arch 5.359 秒。
端到端從啟動 CLI 到本機保存／核對成片，包含程序啟動、容器準備、執行及收回；
Arch 另包含 SSH 傳輸。未獨立量測上傳／下載，不能把總時間扣除 worker 時間直接稱為網路耗時。
本次是小樣本功能驗收，未固定背景負載或冷熱狀態；後段編碼／反例與本機回歸有時間重疊，
不作精密效能比較。Windows 原生 ffmpeg 尚未比較。

目前觀察 S20 本機 Docker 比 Arch 約快 2.84 秒；Arch 是可用的分流選項，
尚無證據證明在共享前景工作時更划算，不預設自動派至 Arch。長鏡、1080p 與平行批次不在本次範圍。
製作端共用 Capabilities.md 的成本與串流能力需要回填此新證據；本次未修改該外部文件。

## 重現與產物

```powershell
.venv/Scripts/python.exe -B examples/accept_clip.py build-arch H:/BeyondTrainingData <新的輸出目錄>
```

輸出目錄必須不存在；acceptance.json 保存逐次時間、任務 ID 與規格，各案例保存 result.json、clip.json、sequence.json、clip.mp4。
本次結果已複製並核對至專案 [data/runs/openbuildnet-clip-20261203](../../data/runs/openbuildnet-clip-20261203/acceptance.json)，原暫存資料保留。
不指定輸出目錄時，驗收腳本預設在專案 data/runs 建立新批次；詳見[成果入口](../../data/README.md)。
