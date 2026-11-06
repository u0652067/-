# 獨立審查請求

**這份文件是審查請求，不是核准。** 它不授權推送、合併、migration、部署、服務重啟或刪除任何東西。

## 1. 審查對象
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| 程式 commit | `678b2809b93db7cb5d7485a4ccbd5a0e294b1bc6` |
| 文件 commit | `e674903`（整合計畫、SOURCE_OF_TRUTH、manifest 驗證）＋其後僅含審查文件的 commit |
| review zip | `data/reports/PIT_institutional_review.zip` |
| zip SHA-256 | `6b9af1f8d5330cdcee6d2d28af5ffe5167cf0f7be750fc12cdd7b6dbe7bfd6cb` |
| 證據目錄 | `evidence/2026-11-05_institutional_pit/` |
| 暫時整合（可重跑 401 項） | `E:/aqt-integ`，分支 `tmp/integ-all`（見 `PIT_ZIP_MANIFEST_VERIFICATION.md`） |

## 2. 需要審查的安全聲明
1. 研究入口只拿到 `ResearchSession`：只有 execute／scalars／scalar／get／add／add_all／flush，必須宣告用途，原生 SQL 與 DDL 拒絕，資料表只限允許清單，寫入只限研究自己的紀錄表。
2. 法人、融資券、估值三張表（含經 `raw_payloads` 的路徑）在研究中不可用；`institutional_as_observed` 只回傳 `fetched_at <= 決策時間` 的版本，歷史資料 fail closed。
3. 研究模組的匯入圖碰不到資料庫、設定、ingest、稽核模組與 API；語法測試禁止驅動程式、環境變數、動態匯入、`eval`/`exec`。
4. `@audit_only` 服務在研究內被拒絕，只回傳摘要，結果不可複製、不可序列化。
5. `fingerprint.py` 改為 SQLAlchemy Core 後與舊的原生 SQL 版本結果相同。
6. 不確定性來源（`ensure_securities` 的 set 迭代順序）已修，測試用多程序驗證；5 組 seed 結果一致。
7. 依賴由含雜湊的 `requirements.lock` 以 `--require-hashes` 安裝，基底映像以 digest 釘住，雜湊錯誤時建置失敗。
8. `SOURCE_OF_TRUTH.md` 對保護範圍的敘述不超出實作（特別檢查有沒有誇大）。

## 3. 不得接受的殘餘風險（請審查者確認文件已誠實揭露，而且沒有被當成已解決）
- 同一程序內有意繞過的程式碼：未隔離（只靠測試減速）。
- 直接資料庫帳號、`psql`、備份檔、`/data/raw`：C3 未落實時不保護；`research_role.sql` 只是提案。
- 允許清單內資料表的 `available_at` 過濾由 `DataView` 負責，`ResearchSession` 不檢查。
- production 沒有此防護：正在執行的是舊映像，修正未進 PR #7、#8、#9。
- 整合過程的衝突修正（`integration_fixes.patch`）尚未成為正式 commit。

## 4. 審查者驗證的命令與預期結果
PowerShell，專案根目錄：
```powershell
git rev-parse 678b2809b93db7cb5d7485a4ccbd5a0e294b1bc6   # 預期：同值，存在
git log --oneline 678b280..claude/pit-institutional      # 預期：僅文件 commit
git diff --stat 678b280 claude/pit-institutional         # 預期：只有 evidence/、TASKS.md、CHANGELOG.md
(Get-FileHash data\reports\PIT_institutional_review.zip).Hash   # 預期：6B9AF1F8D5330CDCEE6D2D28AF5FFE5167CF0F7BE750FC12CDD7B6DBE7BFD6CB
```
測試（需 Docker Desktop；使用拋棄式 `testdb` 容器，不碰正式庫）：
```powershell
cd backend
$env:AQT_IMAGE = "aqt-backend:test"
docker compose --profile test run --rm --build test python -m pytest -q
# 預期：325 passed，0 failed，0 skipped
$env:PYTHONHASHSEED = "15"   # 另測 0、1、39；未設定也要通過
docker compose --profile test run --rm -e PYTHONHASHSEED=15 test python -m pytest -q
# 預期：相同結果
```
邊界測試單獨：`python -m pytest -q tests/test_research_boundary.py tests/test_observed_pit.py`（預期全數通過）。
暫時整合（401 項）：在 `E:/aqt-integ` 以同樣方式執行；預期 401 passed。該工作樹只作證據，審查時不要提交、重置或清理。
依賴：`grep -c -- '--hash=sha256' backend/requirements.lock`（預期每個套件都有雜湊，共 41 個套件）。

## 5. 審查者不需要、也不應該做的事
推送、合併、套用 migration、連正式資料庫、重啟或重建正式容器、刪除 `E:/aqt-integ`。需要這些時請回到討論串，由使用者另行核准。
