# 獨立審查請求（第五輪）

**這份文件是審查請求，不是核准。** 它不授權推送、合併、migration、部署、服務重啟、套用資料庫角色或函式，也不授權刪除任何東西（含 `E:/aqt-integ`、`E:/aqt-integ-pit2`）。

**狀態：PIT 防護未完成：資料庫角色與未測研究入口待處理。** C3（資料庫角色）僅在角色與資料庫端窄介面真正套用後才成立，現在不成立。

## 1. 審查對象
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `79860d30ba652b084664356ab4d20c19b663afcb`（比上一輪的 `b2f7b91` 多了角色 SQL 重寫、`0005c` 提案、兩個測試檔；之後的 commit 只有文件與 verifier） |
| zip 建置 commit | `15315647f4c5a1495ac90bde478f749ee6c47b9b` |
| review zip | `data/reports/PIT_institutional_review.zip` |
| zip SHA-256 | `416d673daaeeda78b016d10909569c4e81f1fbd4de749ba14d3cbbdd11ba4eae` |
| 整合 | `E:/aqt-integ-pit2`，分支 `tmp/integ-pit2`，HEAD `939c3be00561311f8fae489db8a13afad70ee93e`（上一輪的終點是 tag `tmp-pit2-round3-4d11b6e`）；PR #7 `972d9e7` → PR #9 `85f9457` → PIT `b2f7b91` → PR #8 `5c894ae` → 修補 `4d11b6e` → PIT `79860d3`（合併 `1456b7b`）→ 修補 2 `939c3be` |
| 衝突與補丁審查 | `INTEGRATION_CONFLICT_REVIEW.md`（步驟 3、4 共 8 個衝突，步驟 5 的 1 個，補丁 1 SHA-256 `9c83bcc7…a3324`、補丁 2 SHA-256 `c607510b0351ef050691dede21ca4da06f4d1cc33dc063d989642d79aa13d6da`） |
| 資料庫端窄介面提案 | `DB_SIDE_INTERFACE_PROPOSAL.md`、`backend/alembic/proposed/0005c_research_api.py`（只有提案） |
| 獨立 verifier | `verifier/verify_review_package.py`（也在 zip 的 `28_verifier/`） |
| verifier 完整輸出 | `verifier_output/verifier_output.txt`（全部檢查通過；零 MISSING、零 EXTRA） |
| 「blob 相同」清單 | `verifier_output/blob_identical_files.txt`（243 項：成員、git 路徑、git blob id、成員 SHA-256） |

243 項的組成：`02_changed_files/` 175、`24_seed_runs_v6/` 21、`23_integration_pit2/` 10、`27_code/` 13、頂層文件與證據 23、`14_proposed_migration_0005b.py` 1。另有 `01_diff…` 與重新產生的 `git diff` 比對，以及 3 個沒有來源可比的產生檔（`README.md`、`REVIEW_SUMMARY.md`、`SHA256SUMS.txt`，只重算雜湊）。兩份 verifier 輸出不在 zip 內（它們是對 zip 的結果）。verifier 第一次對這個 zip 的草稿執行時抓到我漏列一個成員（`12_role_and_cli_tests_output.txt`），已修正後重建。

## 2. 這一輪針對的缺口與需要審查的聲明
1. **資料庫角色**：`backend/ops/research_role.sql` 對 `institutional_trades`、`margin_trades`、`valuations`、`raw_payloads`、`data_quality_issues` 完全沒有任何權限（也沒有 `ALL TABLES`、預設權限、`PUBLIC`）。靜態測試 `tests/test_research_role_sql.py`（12 項）固定這點，並要求角色的讀取清單與應用層允許清單完全相同。**代價：套用這個角色會讓所有研究命令 `permission denied`**——應用層窄介面透過呼叫者的連線讀那兩張表。因此角色現在不可套用。
2. **資料庫端窄介面**：只提出設計與 migration 方案（`research_api` 函式，`SECURITY DEFINER`，白名單與 `aqt.capability` 逐字相同並有靜態測試比對）。沒有套用、應用程式沒有改為呼叫它、沒有在任何資料庫上跑過。
3. **CLI 入口**：`tests/test_cli_entry_rules.py`（PIT 與整合都跑，7 項）要求每個指令分類、研究指令只用 `research_engine()`、PR #8／#9 的指令在模組出現前被固定為不存在。整合專屬 `tests/test_integration_cli_entries.py`（7 項）直接驅動 `cli.main`：`factor-study`、`research-registry` 必須拿到 `ResearchSession`（purpose＝research），並拒絕受限三表、`raw_payloads`、`data_quality_issues`、未知資料表、原生 SQL 與稽核結果參數；`reconcile-job` 只能在研究之外以應用程式引擎執行，研究內被拒絕，輸出只有摘要。為此整合修補 2 讓這兩個命令把 session 包成 `ResearchSession`。
4. 前幾輪的聲明（窄介面、禁止表優先、observed-data 逐向量測試）不變。
5. 請特別檢查文件有沒有誇大：C3、同程序、整合範圍。

## 3. 不得接受的殘餘風險
- 資料庫角色與 `research_api` 函式只有提案；兩者都沒套用時，`raw_payloads` 與 `data_quality_issues` 只受應用層保護。
- 同一程序內有意繞過的程式碼：未隔離（硬限制）；獨立 runner 是未授權的正式解法。
- quality 旗標整類排除，不是逐筆判斷。
- 整合修補（兩批）尚未成為任何 PR 的 commit；整合是本機暫時驗證；**沒有**執行 `rehearsal2b`、no-cache main 映像重建或部署。
- 用真實研究登入跑 `factor-study`／`research-registry` 的路徑沒有驗證（角色未套用）。
- 研究外的原生 SQL 不分類；正式環境沒有部署。

## 4. 審查者驗證的命令與預期結果
PowerShell，專案根目錄：
```powershell
git rev-parse 79860d3                                    # 預期：79860d30ba652b084664356ab4d20c19b663afcb
git diff --stat 79860d3 15315647f4c5a1495ac90bde478f749ee6c47b9b -- backend                    # 預期：沒有輸出（之後只有文件與 verifier）
(Get-FileHash data\reports\PIT_institutional_review.zip).Hash   # 預期：416d673daaeeda78b016d10909569c4e81f1fbd4de749ba14d3cbbdd11ba4eae
git -C E:/aqt-integ-pit2 rev-parse HEAD                  # 預期：939c3be00561311f8fae489db8a13afad70ee93e
git -C E:/aqt-integ rev-parse HEAD                       # 預期：d602d11dcbb431eeb28861d82169e741a7830140（舊整合沒動）
```
重跑獨立 verifier（唯讀；乾淨程序；不讀任何既有 manifest）：
```powershell
cd $env:SystemRoot\Temp
python -I -B E:\自我成長股票分析\evidence\2026-11-05_institutional_pit\verifier\verify_review_package.py `
  --zip E:\自我成長股票分析\data\reports\PIT_institutional_review.zip --repo E:\自我成長股票分析 --commit 15315647f4c5a1495ac90bde478f749ee6c47b9b `
  --integ E:\aqt-integ-pit2 --old-integ E:\aqt-integ --integ-head 939c3be00561311f8fae489db8a13afad70ee93e `
  --expect-pit 379 --expect-integ 462 --out $env:TEMP\v.txt --list $env:TEMP\l.txt
# 預期：結尾 "SUMMARY: ALL CHECKS PASSED"，結束碼 0；zip SHA-256 為 416d673daaeeda78b016d10909569c4e81f1fbd4de749ba14d3cbbdd11ba4eae
```
測試（需 Docker Desktop；拋棄式 `testdb` 容器，不碰正式庫；**PIT 與整合必須循序執行，不能同時跑**——它們共用同一個測試資料庫容器）：
```powershell
cd backend
$env:AQT_IMAGE = "aqt-backend:test"
docker compose --profile test run --rm --build test python -m pytest -q
# 預期：379 passed，0 failed，0 skipped（約 5 分鐘）；另測 PYTHONHASHSEED=0、1、15、39
cd E:/aqt-integ-pit2/backend                             # 需要 ..\.env（由 .env.example 複製）與 $env:POSTGRES_PASSWORD = "任意用完即丟的值"
docker compose --profile test run --rm --build test python -m pytest -q
# 預期：462 passed，0 failed，0 skipped（約 8 分鐘）
```
變異檢查（我做過；審查者可重做）：把 `raw_payloads` 加進 `research_role.sql` 的 SELECT 清單或加 `GRANT SELECT ON ALL TABLES`；把 `backtest` 改用 `session_scope(engine)`；把整合的 `factor-study`／`research-registry` 改回原始 Session。預期各有測試失敗。

## 5. 審查者不需要、也不應該做的事
推送、合併、套用 migration、連正式資料庫、重啟或重建正式容器、執行 rehearsal2b 或 no-cache main 映像重建、套用資料庫角色或函式、刪除任何工作樹。需要這些時請回到討論串，由使用者另行核准。
