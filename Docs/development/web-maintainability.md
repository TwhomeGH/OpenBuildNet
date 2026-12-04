# Web 前端可讀性盤點

更新日期：2026-12-04。範圍是 `web/` 的 HTML、CSS 與瀏覽器端 JavaScript；這份文件只討論可讀性與結構，不改畫面或行為。

## Phase 1 結果（2026-12-04）

已用 Prettier 3.10.2 格式化，並加入 `Testing/unit/test_web_readability.py`（200 字元上限與 `innerHTML` 檢查）：

| 檔案 | 行數 | 最長一行 | >200 字元 | >500 字元 |
| --- | ---: | ---: | ---: | ---: |
| `web/app.js` | 493 | 197 | 0 | 0 |
| `web/index.html` | 77 | 84 | 0 | 0 |
| `web/style.css` | 562 | 69 | 0 | 0 |

UI 檢查已重跑，畫面與行為不變。Phase 2（ES modules）仍待進行。

## 盤點前基線

| 檔案 | 行數 | 最長一行 | >200 字元 | >500 字元 |
| --- | ---: | ---: | ---: | ---: |
| `web/app.js` | 140 | 792 | 18 | 3 |
| `web/index.html` | 10 | 730 | 4 | 1 |
| `web/style.css` | 2 | 6,673 | 2 | 1 |
| `Testing/ui/dashboard_sampling_check.js` | 121 | 124 | 0 | 0 |
| `Testing/ui/dashboard_lan_check.js` | 115 | 141 | 0 | 0 |

`app.js` 只有 140 行，卻有 89 次 `el()`、26 次 `card.append()`；`renderNodes` 同時處理本機卡片、worker 卡片、相容性提示、LAN token 面板與原始 JSON。`style.css` 幾乎是一整行手工壓縮的內容；`index.html` 也把多個區塊擠在少數長行。相對地，`Testing/ui/` 的檢查腳本維持正常換行，可讀性明顯較好。

## 主要問題

1. **一行的資訊密度過高**：多個語句、巢狀三元與長 template string 擠在同一行，diff 與 review 幾乎只能看整行替換。
2. **單一 render 函式混合多個責任**：`renderNodes` 同時組本機、worker、LAN 存取與相容性內容；任何一個卡片改動都要改同一大段。
3. **手工壓縮 HTML／CSS**：`style.css` 的最長行超過 6,000 字元，定位規則、調整 spacing 或解決 specificity 都很困難。
4. **沒有模組邊界**：API、格式化、DOM helper、任務列表、節點卡片與入口流程都在同一個檔案；沒有 import/export，也沒有對應的單元邊界。
5. **沒有可讀性護欄**：沒有 formatter、lint 或行長測試；下一個功能很容易再把程式壓回長行。
6. **JavaScript 沒有單元測試**：目前只有瀏覽器 UI 檢查；重構時需要把它當作行為護欄，並先建立可讀基線再搬移結構。

## 目標結構

```text
web/
  index.html          版面骨架；script type="module"
  style.css           分區排版（tokens／layout／元件／responsive）
  app.js              入口：導覽、刷新、輪詢
  js/
    api.js            fetch 與錯誤正規化
    dom.js            $、el、badge、fact、metric、countdown
    format.js         時間、位元組、版本、時區
    state.js          常數與共享狀態
    tasks.js          任務列表與詳情
    nodes.js          本機卡片、worker 卡片、LAN 面板、相容性
```

模組使用原生 ES modules，不引入打包器。dashboard 的靜態路由需要增加安全的 `/js/*.js` 服務與測試；`textContent` 與現有的 XSS 防線保持不變。

## 規範

- 一行只做一件事；HTML／CSS／JS 以可讀換行為主，不用手工壓縮。
- 公開函式保持單一責任；render 函式只組畫面，API 與格式化各自獨立。
- 繼續使用 `textContent`，不新增 `innerHTML`。
- 新增的 `web/**/*.js`、HTML、CSS 行長以 200 字元為上限；用測試防止再次壓縮。
- 行為不變；UI 檢查的 13 項取樣檢查與 8 項 LAN 檢查作為回歸門檻。

## 分階段

1. **格式化與護欄（低風險）**：只調整換行與空白，建立行長／`innerHTML`／模組載入的靜態測試；跑 UI 檢查，確認畫面與行為不變。這一步的 diff 應只有格式。
2. **拆成 ES modules**：依上方結構搬移函式，補 dashboard 的 `/js/` 靜態路由與測試；再次跑 UI 檢查與 `pytest`。不要和格式化混在同一個 commit。
3. **選填**：加入 Prettier 或 lint 作開發期檢查；不是執行 dashboard 的必要依賴。

## 決策點

- 格式化工具：建議用 Prettier 做一次性整理（只作為開發工具），再用行長測試守住；若不想新增 Node dev dependency，也可手工分段，效果相同但後續需靠規範維持。
- 模組拆分：建議做，因為 `renderNodes` 與 LAN 面板已經混合太多責任；若只想先降低風險，可只做 Phase 1，之後再拆。
- 不在這次重構改視覺設計或功能；發現的版面問題另案處理。
