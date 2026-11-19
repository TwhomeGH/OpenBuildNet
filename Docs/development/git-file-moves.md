# 搬移檔案與更新 Git 索引

以下以 scripts/test_openbuildnet.py 搬到 Testing/integration/test_openbuildnet.py 為例。依自己的舊、新路徑調整指令，並選擇符合目前狀態的操作。

## 尚未搬移

先建立目的目錄，再用 git mv 一次完成搬移與暫存。

```powershell
New-Item -ItemType Directory -Force Testing/integration | Out-Null
git mv -- scripts/test_openbuildnet.py Testing/integration/test_openbuildnet.py
git diff --cached --summary
```

git mv 會更新工作目錄和索引。暫存後仍需經 commit 才形成版本紀錄。[git mv 官方文件](https://git-scm.com/docs/git-mv)

## 已經手動搬移

若已透過檔案總管、VS Code 或 Move-Item 搬好檔案，直接將舊、新路徑一併暫存。git add -A 會將指定範圍內的刪除、修改與新增更新到索引。

```powershell
git add -A -- scripts/test_openbuildnet.py Testing/integration/test_openbuildnet.py
git status --short
git diff --cached --summary
```

舊路徑即使已經不存在，仍應列入這次的更新範圍。Git 會比較來源與目的內容，符合辨識條件時顯示 rename 與 R。[git add 官方文件](https://git-scm.com/docs/git-add)

## 看懂狀態

git status --short 的左欄表示索引，右欄表示工作目錄。

| 狀態 | 說明與接續操作 |
| --- | --- |
| 舊檔顯示 D、新檔顯示 ?? | 手動搬移尚未完整暫存，將兩條路徑一起加入索引。 |
| R | 已辨識為暫存的搬移，可查看 diff 確認內容。 |
| RM | 搬移已暫存，目的檔又有新的修改。執行 git add -- 目的路徑納入最新內容。 |
| A | 新增檔案。若來源從未被 Git 追蹤，這是正常結果。 |

多個檔案可逐組指定舊、新路徑。若選擇整個目錄暫存，先確認該目錄內的變更都屬於這批提交。

## 搬移同時改了很多內容

Git 依快照內容辨識重新命名。搬移時大幅改寫內容，可能顯示刪除加新增。可先用較低相似度門檻查看比對。

```powershell
git diff --cached --find-renames=30% --summary
git diff --cached --find-renames=30%
```

這個參數調整該次 diff 的顯示門檻。Git 的重新命名判定由比對時推導，提交保存的是檔案快照。審查時確認配對正確，避免低門檻將無關檔案配成搬移。之後規劃大型重構時，可將單純搬移與內容改寫分筆提交，方便追蹤。[git diff 官方文件](https://git-scm.com/docs/git-diff)

## 提交前核對

```powershell
git diff --cached --name-status
git diff --cached --check
git diff --cached
```

核對暫存範圍和內容後，再用中文提交訊息記錄搬移。程式或文件搬家也需同步更新匯入、測試入口、VS Code 任務、上傳腳本與相對連結，並依受影響範圍執行 [Testing](../../Testing/README.md) 的驗證。
