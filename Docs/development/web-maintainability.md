# Web 前端可讀性盤點

更新日期：2026-12-04。範圍是 `web/` 的 HTML、CSS 與瀏覽器端 JavaScript；這份文件只討論可讀性與結構，不改畫面或行為。

## Phase 1 結果（2026-12-04）

已用 Prettier 3.10.2 格式化，並加入 `Testing/unit/test_web_readability.py`（200 字元上限與 `innerHTML` 檢查）：

| 檔案 | 行數 | 最長一行 | >200 字元 | >500 字元 |
| --- | ---: | ---: | ---: | ---: |
| `web/app.js` | 493 | 197 | 0 | 0 |
| `web/index.html` | 77 | 84 | 0 | 0 |
| `web/style.css` | 562 | 69 | 0 | 0 |

UI 檢查已重跑，畫面與行為不變。

## Phase 2 結果（2026-12-04）

入口已拆成原生 ES modules，`app.js` 只保留摘要、輪詢、導覽與事件綁定；dashboard 增加 `/js/*.js` 靜態路由，模組仍走同一套 token 與 Host 邊界。

| 檔案 | 行數 | 最長一行 | >200 字元 |
| --- | ---: | ---: | ---: |
| `web/app.js` | 87 | 92 | 0 |
| `web/js/api.js` | 10 | 65 | 0 |
| `web/js/dom.js` | 83 | 75 | 0 |
| `web/js/format.js` | 77 | 197 | 0 |
| `web/js/state.js` | 15 | 93 | 0 |
| `web/js/tasks.js` | 139 | 98 | 0 |
| `web/js/nodes.js` | 294 | 169 | 0 |
| `web/js/overview.js` | 153 | 97 | 0 |
| `web/js/types.d.ts` | 141 | 50 | 0 |
| `web/index.html` | 108 | 84 | 0 |
| `web/style.css` | 801 | 69 | 0 |

`nodes` 內再拆成 `renderLocalCard`、`renderLanAccess`、`renderWorkerCard`、`renderCompatibility`、`renderWorkerRuntime`、`renderWorkerResources` 與 `renderWorkerRaw`，不再由單一 `renderNodes` 承擔所有責任。

- `test_web_readability.py` 新增：HTML 必須以 `type="module"` 載入入口；`app.js` 與 `web/js/*.js` 的相對 import 必須指向存在的檔案。
- `test_dashboard.py` 新增：`/js/*.js` 的 MIME、路徑跳脫拒絕，以及 LAN 來源仍需 token。
- UI 回歸：取樣 13/13、LAN 8/8、任務與成果 35 筆且無 JavaScript 錯誤；證據在 `data/runs/20261204T043325Z-web-modules/`。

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

## 目前結構（Phase 2 已完成）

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
    overview.js       全局節點摘要與最近本機結果
    types.d.ts        前端資料形狀（TypeDoc 用，不進瀏覽器）
```

模組使用原生 ES modules，不引入打包器。dashboard 的 `/js/*.js` 路由已限制檔名字元並沿用 token 與 Host 檢查；`textContent` 與現有的 XSS 防線保持不變。前端公開函式與 `types.d.ts` 以 JSDoc／TypeDoc 產生 `Docs/reference/web`；`Testing/ui` 的 Node 測試工具不在此參考範圍。

## 版面與響應式（2026-12-04）

- 頁面左右留白 `clamp(22px, 2.6vw, 48px)`；`main` 與側欄底部保留 72px 安全間距，避免頁尾被 Windows 工作列或平板手勢區遮住。
- 1500px 以上全局總覽採節點表與最近結果左右並排；較窄時改上下堆疊，減少向下捲動。
- 1100px 以下側欄改為頂部導覽；820px 以下節點表改為帶欄位標籤的卡片；650px 以下摘要改兩欄。
- 900px 以下任務統計改兩欄、設備卡改單欄、任務列表上限 360px；650px 以下任務列表 300px、篩選輸入全寬、節點卡內距 18px。
- 手機卡片以 `data-label` 顯示欄位名稱；表頭保留給輔助技術，不以 `display:none` 移除。
- `Testing/ui/dashboard_overview_check.js` 以 `--width`／`--height` 驗證 1600、1920、1024、768、390；`dashboard_tasks_check.js` 檢查任務列表與詳情的手機排版。

## 規範

- 一行只做一件事；HTML／CSS／JS 以可讀換行為主，不用手工壓縮。
- 公開函式保持單一責任；render 函式只組畫面，API 與格式化各自獨立。
- 繼續使用 `textContent`，不新增 `innerHTML`。
- 新增的 `web/**/*.js`、HTML、CSS 行長以 200 字元為上限；用測試防止再次壓縮。
- 行為不變；UI 檢查的 13 項取樣檢查與 8 項 LAN 檢查作為回歸門檻。

## 分階段

1. **格式化與護欄（已完成）**：只調整換行與空白，建立行長／`innerHTML`／模組載入的靜態測試；跑 UI 檢查，確認畫面與行為不變。這一步的 diff 只有格式。
2. **拆成 ES modules（已完成）**：依上方結構搬移函式，補 dashboard 的 `/js/` 靜態路由與測試；再次跑 UI 檢查與 `pytest`。與格式化分開提交。
3. **選填**：加入 Prettier 或 lint 作開發期檢查；不是執行 dashboard 的必要依賴。

## 決策點（已落地）

- 格式化工具：使用 Prettier 3 做一次性整理，只用行長測試守住；沒有把 Prettier 加進執行期依賴。
- 模組拆分：已拆成 `api`、`dom`、`format`、`state`、`tasks`、`nodes`；`nodes` 內部再依卡片責任拆函式。
- 不在這次重構改視覺設計或功能；發現的版面問題另案處理。
