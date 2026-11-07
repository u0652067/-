# 獨立審查請求（第七輪）

**這份文件是審查請求，不是核准。** 它不授權推送、合併、migration、部署、服務重啟、套用資料庫角色或函式，也不授權刪除任何東西（含 `E:/aqt-integ`、`E:/aqt-integ-pit2`）。

**狀態：PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護；研究 CLI 在未設定研究登入時僅有應用層（C3 未成立）。** **C3（資料庫角色）與資料庫端強制目前仍未成立；同程序不受信任策略仍不受保護。**

## 1. 審查對象
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `96f0c066c60bb4619558301307798610de54cfef`（相對上一輪 `9a086b3`：`capability.py`、`fingerprint.py`、`records.py`、`db.py`、`config.py`、`cli.py`、`.env.example`、提案 `0005c`、新增 `ops/privilege_check.py` 與四個測試檔；之後的 commit 只有文件與 verifier） |
| zip 建置 commit | `8f0b6bf3d881c08c83867f10249aa5ff710eb8ff` |
| review zip | `data/reports/PIT_institutional_review.zip` |
| zip SHA-256 | `87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844` |
| 整合 | `E:/aqt-integ-pit2`，HEAD `24b54d0f6da029dad8a09c86d47005e64f4dd101`；… → 步驟 7（PIT `28d7658`，`c59d3ee`，2 個衝突）→ 修補 4 `067a3e6` → 步驟 8（PIT `96f0c06`，無衝突） |
| 衝突與補丁審查 | `INTEGRATION_CONFLICT_REVIEW.md`（含步驟 7、8 與修補 4；修補 4 SHA-256 `48da492175946c7c2053dbed8c7ac087482b151a9cacf4ac1be093f7de051a8f`） |
| 權限驗證（拋棄式 PostgreSQL） | `isolation/privilege_check_output.txt`（43 項全過；**不證明 C3**）；腳本 `backend/ops/privilege_check.py` |
| 隔離與事故證據 | `isolation/`：`INCIDENT_SHARED_TESTDB_DEADLOCK.md`、`prod_containers_before.txt`／`prod_containers_after.txt`（逐項相同）、`repro_*.txt`；先前輪次的矩陣含失敗與中斷輸出：`30_previous_rounds/`（zip 內）與 repo 中的 `seed_runs_v6/`、`seed_runs_v7/`（未覆蓋、未刪除） |
| 獨立 verifier | `verifier/verify_review_package.py`；完整輸出 `verifier_output/verifier_output.txt`（全部檢查通過） |
| 「blob 相同」清單 | `verifier_output/blob_identical_files.txt`（387 項） |

387 項的組成：`02_changed_files/` 248、`24_seed_runs_v8/` 24、`30_previous_rounds/` 53、`29_isolation/` 6、`23_integration_pit2/` 14、`27_code/` 18、頂層文件與證據 23、`14_proposed_migration_0005b.py` 1（以 `verifier_output.txt` 的「expected N, present N」為準）。另有 `01_diff…` 與重新產生的 `git diff` 比對，以及 3 個沒有來源可比的產生檔（`README.md`、`REVIEW_SUMMARY.md`、`SHA256SUMS.txt`，只重算雜湊）。兩份 verifier 輸出不在 zip 內。這一輪 verifier 又抓到我一個錯誤（整合測試檔副本多了結尾換行），已修正後重建。

## 2. 這一輪的修正與需要審查的聲明
1. **`raw_payload_marker(decision_at, since, as_of)`**：與 `observed_payloads` 完全相同的時間與資料範圍契約；`since`、`as_of` 必須是 `date` 且 `since < as_of`；缺漏、反轉、空、型別錯誤 fail closed。`records.data_version` 傳入真正的指紋窗口（含 400 天 lookback）與結束日 18:00。窗口外（未來日期、很早以前）的合法 payload 不會改變 marker／資料版本／manifest／指紋（`tests/test_pit_window.py`）。提案函式同契約，缺值 `RAISE`。
2. **資料庫權限驗證**：`privilege_check.py` 每次新建並銷毀一個 PostgreSQL 專案，不使用 Alembic，原樣套用 `research_role.sql` 與 `0005c` DDL，以 `aqt_research` 實連：五張表七種權限全是 `f`、實際 `permission denied`；三個函式只有 `EXECUTE`；函式回傳符合時間與日期範圍，缺 cutoff／缺範圍／非白名單資料集被拒。**這只證明提案可行。**
3. **研究 CLI**：無研究登入時一律標示「僅應用層、C3 未成立」（日誌、stderr、JSON `protection`）；設定了研究登入也標示 C3 未成立；`AQT_RESEARCH_REQUIRE_LOGIN=true` 時缺研究登入就拒絕執行。預設仍是開發回退（只有應用層）。沒有改動任何正式環境設定。
4. 前幾輪的聲明不變（窄介面、禁止表優先、必填 cutoff、指紋截止的語意變更與 PR #8 配合）。
5. 請特別檢查文件有沒有誇大：C3、資料庫端強制、同程序、整合範圍、權限驗證的意義。

## 3. 不得接受的殘餘風險
- 資料庫端強制與資料庫角色未成立：角色與 `research_api` 函式只有提案、只在拋棄式資料庫驗證過；應用程式沒有呼叫這些函式；套用角色而沒有函式會讓研究命令停擺；研究行程若同時持有應用程式登入，角色形同虛設。
- 預設下（沒設研究登入、`AQT_RESEARCH_REQUIRE_LOGIN` 關）研究指令只有應用層保護。
- 同程序不受信任的策略仍不受保護（硬限制）；獨立 runner 是未授權的正式解法。
- quality 旗標整類排除，不是逐筆判斷；資料指紋在視窗最後決策時間截止（語意變更，需審查者接受）。
- 整合修補（四批）尚未成為任何 PR 的 commit；整合是本機暫時驗證；**沒有**執行 `rehearsal2b`、no-cache main 映像重建或部署；用真實研究登入跑研究命令的路徑沒有驗證。
- 事故（共用測試資料庫的 deadlock，與我刪掉被污染輸出的疏失）、第六輪整合矩陣的一次失敗與一次中斷：全部保留。

## 4. 審查者驗證的命令與預期結果
PowerShell，專案根目錄：
```powershell
git rev-parse 96f0c06                                    # 預期：96f0c066c60bb4619558301307798610de54cfef
git diff --stat 96f0c06 8f0b6bf3d881c08c83867f10249aa5ff710eb8ff -- backend .env.example       # 預期：沒有輸出（之後只有文件與 verifier）
(Get-FileHash data\reports\PIT_institutional_review.zip).Hash   # 預期：87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844
git -C E:/aqt-integ-pit2 rev-parse HEAD                  # 預期：24b54d0f6da029dad8a09c86d47005e64f4dd101
git -C E:/aqt-integ rev-parse HEAD                       # 預期：d602d11dcbb431eeb28861d82169e741a7830140（舊整合沒動）
```
重跑獨立 verifier（唯讀；乾淨程序；不讀任何既有 manifest；會用 `docker inspect` 唯讀查三個正式容器）：
```powershell
cd $env:SystemRoot\Temp
python -I -B E:\自我成長股票分析\evidence\2026-11-05_institutional_pit\verifier\verify_review_package.py `
  --zip E:\自我成長股票分析\data\reports\PIT_institutional_review.zip --repo E:\自我成長股票分析 --commit 8f0b6bf3d881c08c83867f10249aa5ff710eb8ff `
  --integ E:\aqt-integ-pit2 --old-integ E:\aqt-integ --integ-head 24b54d0f6da029dad8a09c86d47005e64f4dd101 `
  --prod-before E:\自我成長股票分析\evidence\2026-11-05_institutional_pit\isolation\prod_containers_before.txt `
  --expect-pit 438 --expect-integ 525 --out $env:TEMP\v.txt --list $env:TEMP\l.txt
# 預期：結尾 "SUMMARY: ALL CHECKS PASSED"，結束碼 0；zip SHA-256 為 87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844
```
重跑權限檢查（需要 Docker Desktop 與主機的 Python；會建立並銷毀自己的專案，不碰任何既有容器）：
```powershell
python backend\ops\privilege_check.py --out $env:TEMP\priv.txt     # 預期：SUMMARY: ALL 43 CHECKS PASSED，結束碼 0
```
測試（需 Docker Desktop；**每次執行請用自己的 compose 專案名稱**，例如 `docker compose -p myreview-1 …`，跑完 `docker compose -p myreview-1 --profile test down`；**不要**使用專案 `aqt`，也不要讓兩個測試共用同一個專案）：
```powershell
cd backend
$env:AQT_IMAGE = "aqt-backend:review"; $env:POSTGRES_PASSWORD = "任意用完即丟的值"
docker compose -p myreview-1 --profile test run --rm --build test python -m pytest -q
# 預期：438 passed，0 failed，0 skipped（約 6 分鐘）；另測 PYTHONHASHSEED=0、1、15、39（各用自己的專案名稱）
cd E:/aqt-integ-pit2/backend                             # 需要 ..\.env（由 .env.example 複製）
docker compose -p myreview-2 --profile test run --rm --build test python -m pytest -q
# 預期：525 passed，0 failed，0 skipped（約 10 分鐘）
```
變異檢查（我做過；審查者可重做）：marker 拿掉 `data_date > since AND <= as_of`；把 `datetime` 當 `date` 收；`research_engine()` 在 `research_require_login` 開啟時照樣回退；在 `research_role.sql` 加 `raw_payloads` 的 SELECT。預期各有測試失敗。

## 5. 審查者不需要、也不應該做的事
推送、合併、套用 migration、連正式資料庫、重啟或重建正式容器、執行 rehearsal2b 或 no-cache main 映像重建、套用資料庫角色或函式、刪除任何工作樹。需要這些時請回到討論串，由使用者另行核准。
