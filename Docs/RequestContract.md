# 請求授權與版本協商草案

本文件延伸[節點服務契約](ServiceContract.md)，定義 0.1-draft1 的請求外層與版本協商。Schema 與驗證工具已建立。build.runner 已接入本地授權紀錄的根請求，版本協商流程與跨節點委派授權仍待實作。

## 服務請求

[請求 Schema](../schemas/service-request.schema.json) 的主要欄位如下。[建構提交範例](../examples/requests/build-submit.json) 將既有任務放入 parameters.task，示範遷移時的包裝方式。

| 欄位 | 語意 |
| --- | --- |
| contract_version、request_id | 選定的共用契約版本，以及此次提交的去重識別。 |
| caller_id | 實際發起此次呼叫的身分，接收端需與已認證連線綁定。 |
| target | 目標節點、服務、服務類型與服務版本。 |
| operation、parameters | 操作名稱與服務專屬參數，由個別服務繼續驗證。 |
| authorization | 可信授權紀錄的 issuer_id、grant_id 與 revision。 |
| policy_revision | 呼叫者預期套用的接收端本地政策修訂。 |
| submitted_at、expires_at | UTC 提交時間與最晚有效期限。 |
| input_refs | 不可變資料識別，接收端核對參照及內嵌資料的對應與權限。 |
| limits | 本次的時間、總嘗試次數、最大委派深度與再委派目標限制。 |
| delegation | 根請求、父請求與目前深度。 |
| required_extensions、extensions | 必要擴充及其資料，處理規則沿用服務描述。 |

authorization 提供接收端可查證的授權紀錄識別。接收端從事先信任的來源或本地紀錄取得授權，核對簽發者、被授權者、目標服務、操作、資料範圍、時效、修訂與撤銷狀態。未知簽發者、無法取得紀錄或缺少可驗證授權鏈時拒絕。憑證與簽章的具體傳輸格式仍需後續定義。

limits 用於縮小原始授權範圍。實際限制取原始授權、本地政策與請求限制的交集。時間限制同時受授權及請求的絕對有效期限約束，執行計時使用單調時鐘。總嘗試預算包含重試，由任務擁有者或受授權的協調者一致記帳。

input_refs 的名稱與 parameters 中的內嵌資料都需核對。接收端驗證快照身分、不可變內容與資料存取範圍，並在接受時固定輸入。快照摘要與去重內容指紋的標準化規則需在 build.runner 遷移時定義。

## 委派限制

根請求的 depth 為 0，parent_request_id 為 null，root_request_id 等於自身 request_id。子請求必須引用已查證的父請求，depth 等於父請求加一，且使用相同根請求識別。

max_delegation_depth 以整條鏈的根請求為起點計算，子請求承接可用上限。allowed_targets 列出允許再委派的節點及服務，空清單表示禁止再委派。當前呼叫目標另由原始授權及本地政策確認。

父子請求的期限、預算、資料及工具權限逐層取交集。接收端核對鏈中是否重複、超出深度或預算，以及接收者是否獲准取得資料。父 ID 需經可信紀錄或可驗證的授權鏈查證。

Schema 已檢查根請求的父欄位、子請求必須提供父 ID，以及非負深度。根 ID 相等、父子深度關係、授權鏈及累積預算屬於接收端語意驗證。

## 版本協商

[協商 Schema](../schemas/negotiation.schema.json) 包含三種訊息。[協商請求](../examples/negotiation/build-request.json)、[接受回覆](../examples/negotiation/accepted.json)與[拒絕回覆](../examples/negotiation/rejected.json)皆為虛構範例。

1. 呼叫者在已認證連線中送出 negotiate，提供支援的共用與服務版本、目標及必要擴充。
2. 接收端確認呼叫者可查詢該服務，依本地偏好從雙方支援版本的交集中選擇，並確認必要擴充全部可用。
3. 接受回覆以相同 request_id 關聯請求，包含選定版本、目標、政策修訂、支援擴充及有效期限。
4. 呼叫者核對回覆身分、目標、選定版本確實列在提案內，以及必要擴充受到支援。到期後重新協商。
5. 後續每次操作仍重新驗證授權、政策修訂及資源。協商回覆提供格式相容資訊。

無共同版本或必要擴充時回報具體拒絕原因。服務資訊的揭露依本地政策處理。舊 CLI 的遷移方式由明確的相容策略決定，協商失敗應先回報原因。

第一版協商外層使用固定 negotiation_version，讓雙方先辨識訊息。Schema 檢查接受回覆含有選定版本、拒絕回覆含有原因。回覆與原請求的關聯、版本交集、服務擁有者及時效需由接收端與呼叫者查證。

## 結構驗證

[驗證工具](../scripts/validate_contract.py) 使用本機 schemas 目錄的參照並啟用日期格式檢查，需要 jsonschema 的 format-nongpl 額外依賴。已有 uv 時，可在 repo 根目錄執行以下命令。

```powershell
uv run --no-project --python python --with "jsonschema[format-nongpl]" python -B scripts/validate_contract.py schemas/service-request.schema.json examples/requests/build-submit.json
uv run --no-project --python python --with "jsonschema[format-nongpl]" python -B scripts/validate_contract.py schemas/negotiation.schema.json examples/negotiation/build-request.json examples/negotiation/accepted.json examples/negotiation/rejected.json
```

工具回傳 0 表示結構全部符合，1 表示資料不符合，2 表示檔案、依賴或 Schema 有問題。格式驗證之後接續執行身分、政策、時效及授權鏈檢查。

本次驗證六份範例，並確認十二種錯誤資料會被拒絕，涵蓋缺授權、額外授權欄位、無效日期、委派深度、空版本清單與混用的協商回覆欄位。範例時間、身分與授權 ID 都是測試資料。

接續以 build.runner 接入版本協商關聯與獨立執行 ID，再逐步驗收串流推論、取消及跨節點委派。

## 已接入的根建構請求

受限入口由 SSH authorized_keys 的強制命令指定 `receive --caller-id <已登記身分> --policy <本地政策路徑> --schema-directory <Schema 目錄>`。SSH 金鑰與 caller_id 的對應由節點管理員建立。接收端將連線入口給定的身分與請求中的 caller_id 比對。

[本地政策範例](../examples/policies/build-receiver.json) 定義節點與服務、政策修訂、可信簽發者及授權紀錄。例中的時間與身分需要由管理員設定。[政策 Schema](../schemas/build-policy.schema.json) 驗證格式，接收端再檢查授權主體、修訂、撤銷、期限與操作範圍。本地政策檔及受限入口由可信管理員保管。

第一版支援 submit 與 diagnostics。根請求使用 depth 0、相同的 root_request_id、空 input_refs 及 max_attempts 1。submit 接受 parameters.task 中的內嵌文字快照，並核對 allow_inline_input 授權。引用式快照、再委派、重試與其他操作會明確拒絕。

授權檢查在處理前及接單鎖內各執行一次。實際建構時限取任務、請求與授權上限的最小值，另受請求及授權的絕對到期時間約束。準備期間到期時回報 authorization_expired，執行中到期時停止容器。執行中的即時撤銷與取消傳遞仍待接入。

同一 caller_id 與 request_id 的已驗證請求會建立持久收據。接收端對解析後的 JSON 以鍵排序及固定分隔符產生本地指紋，拒絕相同 ID 搭配不同內容。重送相同內容時先重新查證目前授權，再回傳既有結果。結果檔已遺失時回報 result_unavailable。已登記但未完成收據的執行回報 execution_unresolved，等待查證。這是接收端的本地去重格式，跨語言的快照摘要格式仍待定義。

Windows 提交端可執行 `python scripts/openbuildnet_peer.py invoke <受限 SSH 別名> <請求 JSON> --output <既有目錄>`。受限入口要求新格式，舊 submit 封包會被拒絕。既有開發管理入口使用原有命令。

已完成本機與 Arch 授權回歸，並透過 Windows → Arch 受限金鑰實測建構、相同 ID 重送、偽造身分、政策修訂不符及舊格式繞過拒絕。獨立執行 ID、版本協商處理器及跨節點授權證明仍待實作。
