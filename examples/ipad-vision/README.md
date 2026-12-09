# iPad Vision OCR 最小實驗

## v3：預覽與區域比較（待實機驗收）

v2 已收到 photos_picker 實機報告：2360×1640、Vision 0.753 秒、兩筆文字，信心值皆約 0.3。日期 2026.11.05 被辨識為 202611）.05，說明流程成功不代表品質通過。

v3 保留檔案／照片入口，新增套用 EXIF 方向的縮圖預覽、綠色辨識框、橘色辨識區域、四個區域調整滑桿及辨識文字列表。這是 Vision regionOfInterest，不會另存裁切圖片或放大重取樣。預覽使用縮圖，OCR 仍使用原匯入位元組。

1. 完整替換 ContentView.swift，執行後選取同一張日期圖。
2. 首次自動辨識整圖，先匯出報告。
3. 按「中央日期範圍」，用滑桿調整橘框，確保日期完整包含在框內。
4. 按「辨識目前範圍」，匯出第二份報告。綠框與文字只有重新辨識後才更新。
5. 比較文字、信心值、vision_seconds；兩份 input.sha256 應相同。報告 schema 為 v3，region_of_interest 保存實際使用的範圍。
6. 按「整張圖片」再辨識，驗證可回復；另測 EXIF 旋轉圖、窄視窗及重選圖片，核對框線位置。

尚未在 Apple SDK 編譯或 iPad 驗證 v3；尤其需實機核對區域辨識回傳框與縮圖的對齊，不宣稱已提升辨識品質。移動橘框不會更改既有報告，匯出的是最後完成的那次辨識。

官方座標規格：[Vision regionOfInterest](https://developer.apple.com/documentation/vision/vnimagebasedrequest/regionofinterest)。

狀態：v1 已收到 iPadOS 27.3（24C65）實機報告：1672×941 PNG、45 筆文字區塊、Vision 1.122 秒、分析 1.156 秒；文字正確率與來源雜湊尚未獨立核對。v2 新增照片選取，實機編譯曾回報報告字典型別推導逾時；目前已拆成明確型別的 input／engine／timing，尚待重新編譯與實機驗收。新版 onChange 需要 iPadOS 17 以上及相容版本的 Swift Playgrounds；若專案仍以 16 為部署目標，請將部署目標調至 17 以上。實際 Playgrounds 最低系統要求以 App Store 顯示為準。

## 在 iPad 執行

1. 從 App Store 安裝 Apple 的 Swift Playgrounds。
2. 建立新的「App」專案，保留自動產生的 App 入口。
3. 將本資料夾的 `ContentView.swift` 完整內容替換專案原有的 `ContentView.swift`。不要新增第二個同名 View 或第二個 `@main`。
4. 執行 App，按「從檔案選取」選 PNG/JPEG，或「從照片選取」直接選一張照片。照片途徑會由 ImageIO 解碼系統提供的圖片表示；HEIC 等格式仍須實機驗證。
5. 保持 App 在前景，完成後核對畫面上的文字及 JSON，按「匯出 JSON 報告」保存。
6. 將報告和原始圖片帶回 Windows，保存於專案 `data/runs/ipad-vision/` 下自訂案例目錄；保留舊案例，不覆寫。不要將私人圖片或辨識文字提交 Git。

本原型無外部套件、無網路上傳、無相簿全庫權限需求。語言依裝置 Vision 實際支援篩選繁體中文與英文；報告會列出要求和實際選用的語言。

## v2 照片選取與報告差異

- 使用系統 PhotosPicker，僅取得使用者所選項目，不需要開啟整個相簿的存取權。
- iCloud 照片可能由系統下載；離線下載失敗會顯示錯誤並允許重選。App 不主動上傳圖片。
- 新報告 schema 為 `openbuildnet.ipad-vision-ocr.v2`，input.source 區分 file_importer 與 photos_picker。
- 照片檔名使用 selected-photo 替代標籤；hash_scope 為 imported_image_bytes。系統提供的表示可能與另行匯出的相簿原始檔不同，雜湊不可直接混比。
- 每次成功匯出建議名稱均不同，避免三次量測互相覆寫。系統儲存對話框仍允許自行修改名稱。
- 照片先透過 Data 載入，再檢查 20 MiB 與 1,200 萬像素限制；20 MiB 是分析輸入限制，不是照片載入階段的記憶體硬上限。
- 實機需驗證：相簿 PNG/JPEG、HEIC、同圖重選、取消選取、iCloud 離線失敗後重試，以及原檔案選取與 JSON 匯出回歸。取消選取保留上一份已完成報告；開始新分析則清空舊報告。

## 第一輪驗收

| 案例 | 檢查 |
| --- | --- |
| 清晰英文文字 PNG | 人工逐字核對，保存錯字，不能只看 succeeded |
| 清晰繁體中文 PNG | 確認 selected_languages 包含 zh-Hant，再核對文字 |
| 無字圖片 | 可成功但 observations 為空；不自動判為辨識失敗 |
| 有 EXIF 旋轉的 JPEG | 核對方向與辨識內容；尺寸記錄的是編碼尺寸 |
| 損壞圖片／超限檔案 | 顯示錯誤、清除上一份結果、可以重新選圖 |

同一張圖片重跑三次，保留各份報告與 run_id，分開比較第一次與後續耗時。
Windows 可用 `Get-FileHash -Algorithm SHA256 <原始圖片>` 核對 input.sha256（忽略大小寫）。
邊界框為套用 EXIF 方向後影像的正規化座標，原點在左下；信心值不是人工正確率。
v2 analysis_seconds 包含解碼資訊、語言查詢與雜湊等處理，但不含圖片匯入、iCloud 下載、JSON 編碼或匯出；與包含讀檔的 v1 不宜直接比較。vision_seconds 只涵蓋 Vision perform。

## 範圍

這是 iPad 本地能力實驗，不是正式 qa.frame，也尚未接入 dashboard。報告使用獨立 schema，不能偽裝成已通過 worker 契約的 result.json。
下一階段根據實機報告固定輸入輸出契約，再加報告匯入／dashboard 呈現；最後才研究遠端派工及背景執行。
失敗目前顯示在 App，不匯出失敗 JSON。尚未量測 RAM、功耗或熱降頻，不宣稱 iPad 比 Arch 快。

## 官方參考

- [Swift Playgrounds](https://developer.apple.com/documentation/swift-playgrounds)
- [PhotosPicker](https://developer.apple.com/documentation/photosui/photospicker)
- [VNRecognizeTextRequest](https://developer.apple.com/documentation/vision/vnrecognizetextrequest)
- [Vision 支援語言查詢](https://developer.apple.com/documentation/vision/vnrecognizetextrequest/supportedrecognitionlanguages())
