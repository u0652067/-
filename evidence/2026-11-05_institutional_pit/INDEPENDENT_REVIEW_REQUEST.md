# 獨立審查請求（第六輪）

**這份文件是審查請求，不是核准。** 它不授權推送、合併、migration、部署、服務重啟、套用資料庫角色或函式，也不授權刪除任何東西（含 `E:/aqt-integ`、`E:/aqt-integ-pit2`）。

**狀態：PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護（應用層的時間截止已強制並有回歸測試）。** **C3（資料庫角色）與資料庫端強制目前仍未成立；同程序不受信任策略仍不受保護。**

## 1. 審查對象
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `9a086b3f7e45cd3ebece6a193bc815dfa4b05ccf`（相對上一輪 `79860d3`：`capability.py`、`fingerprint.py`、`records.py`、提案 `0005c`、`test_pit_cutoffs.py`、三個既有測試的調整；之後的 commit 只有文件與 verifier） |
| zip 建置 commit | `300e909daeb426b3c1cc49f6711e28d4794ba550` |
| review zip | `data/reports/PIT_institutional_review.zip` |
| zip SHA-256 | `a8a86d22a30e457aa7fdd59e8d5b6e1a8506599bc460723863097f1f412b9835` |
| 整合 | `E:/aqt-integ-pit2`，HEAD `847a4457798541acfa3126255f3ba088c805075a`；… → 修補 2 `939c3be` → 步驟 6 併入 PIT `9a086b3`（合併 `8055ad6`，1 個文件衝突）→ 修補 3 `847a445` |
| 衝突與補丁審查 | `INTEGRATION_CONFLICT_REVIEW.md`（現含步驟 6 與修補 3；修補 3 SHA-256 `69bebf2113958eec2bab41af83ecf6e76cf17313250933e53b44df4e4dca59d7`） |
| 隔離與事故證據 | `isolation/`：`INCIDENT_SHARED_TESTDB_DEADLOCK.md`、`prod_containers_before.txt`、`prod_containers_after.txt`、`repro_pit.txt`、`repro_integ.txt` |
| 獨立 verifier | `verifier/verify_review_package.py`；完整輸出 `verifier_output/verifier_output.txt`（全部檢查通過） |
| 「blob 相同」清單 | `verifier_output/blob_identical_files.txt`（303 項） |
| 資料庫端提案 | `DB_SIDE_INTERFACE_PROPOSAL.md`、`backend/alembic/proposed/0005c_research_api.py`（只有提案） |

303 項的組成：`02_changed_files/` 216、`24_seed_runs_v7/` 32、`29_isolation/` 5、`23_integration_pit2/` 12、`27_code/` 14、頂層文件與證據 23、`14_proposed_migration_0005b.py` 1（216＋32＋5＋12＋14＋23＋1＝303）。另有 `01_diff…` 與重新產生的 `git diff` 比對，以及 3 個沒有來源可比的產生檔（`README.md`、`REVIEW_SUMMARY.md`、`SHA256SUMS.txt`，只重算雜湊）。兩份 verifier 輸出不在 zip 內。verifier 在這一輪又抓到我兩次漏列成員（`27_code/tests/test_pit_cutoffs.py`、前一輪的 `12_…`），都已修正後重建。

## 2. 這一輪的修正與需要審查的聲明
1. **`raw_payload_marker(decision_at)`**：必填、時區感知；只計入與 `observed_payloads` 相同的兩個法人資料集與來源、`fetched_at <= decision_at`、200、解析成功的 payload。較晚取得或修訂的 payload 不會改變較早決策日的 marker。提案的資料庫函式同語意，缺值 `RAISE`。
2. **`quality_view(known_at)`**：無預設值；缺值、naive、非 datetime 一律拒絕；永遠要求 `known_at` 與 `effective_at` 都不晚於 cutoff，且限白名單資料集。每個研究呼叫點（universe、tradability、fingerprint、data_version）都帶 cutoff，由 spy 與 AST 掃描固定。提案的 `quality_issues(known_at)` 缺值 `RAISE`。
3. **資料指紋與資料版本**在視窗最後一個決策時間截止：視窗結束之後才知道的旗標或 payload 不會改變該視窗的資料版本。**這是語意變更**：`tests/test_backtest.py` 一個斷言改了；整合的 PR #8 `test_needs_rerun_and_revised_data_are_not_evidence` 也要配合（修補 3）。請審查者判斷這個取捨（PIT 的「較晚才知道的東西不可改變較早的資料版本」 vs PR #8 的「指紋變了就代表證據過期」）。
4. **提案函式的測試只固定語意**：`tests/test_pit_cutoffs.py` 把函式本體在拋棄式測試資料庫建起來並與 SQLAlchemy 實作逐一比對；**不代表任何角色或權限被資料庫強制**，沒有在其他資料庫套用。
5. **隔離**：每個種子、每個目標、每次最小重現都用自己的 compose 專案與測試資料庫容器；日誌逐次記錄容器名稱／ID 與 `down` 後剩 0 個容器；verifier 重新計算並比對，也用唯讀的 `docker inspect` 比對正式容器與 before 快照。
6. 文件對 C3、資料庫端強制、同程序、整合範圍的敘述沒有超出實作（請特別檢查有沒有誇大）。

## 3. 不得接受的殘餘風險
- 資料庫端強制與資料庫角色未成立：角色與 `research_api` 函式只有提案；套用角色而沒有函式會讓所有研究命令停擺。目前 `raw_payloads`、`data_quality_issues` 只受應用層保護。
- 同程序不受信任的策略仍不受保護（硬限制）；獨立 runner 是未授權的正式解法。
- quality 旗標整類排除，不是逐筆判斷；資料指紋的語意變更需要審查者接受。
- 整合修補（三批）尚未成為任何 PR 的 commit；整合是本機暫時驗證；**沒有**執行 `rehearsal2b`、no-cache main 映像重建或部署；用真實研究登入跑研究命令的路徑沒有驗證。
- 事故：我曾讓兩個測試共用一個測試資料庫造成 deadlock，並刪掉了被污染的輸出（疏失，見事故紀錄）；整合矩陣第一次失敗、第二次被中斷過一次，兩次的輸出／日誌都保留。

## 4. 審查者驗證的命令與預期結果
PowerShell，專案根目錄：
```powershell
git rev-parse 9a086b3                                    # 預期：9a086b3f7e45cd3ebece6a193bc815dfa4b05ccf
git diff --stat 9a086b3 300e909daeb426b3c1cc49f6711e28d4794ba550 -- backend                    # 預期：沒有輸出（之後只有文件與 verifier）
(Get-FileHash data\reports\PIT_institutional_review.zip).Hash   # 預期：a8a86d22a30e457aa7fdd59e8d5b6e1a8506599bc460723863097f1f412b9835
git -C E:/aqt-integ-pit2 rev-parse HEAD                  # 預期：847a4457798541acfa3126255f3ba088c805075a
git -C E:/aqt-integ rev-parse HEAD                       # 預期：d602d11dcbb431eeb28861d82169e741a7830140（舊整合沒動）
```
重跑獨立 verifier（唯讀；乾淨程序；不讀任何既有 manifest；會用 `docker inspect` 唯讀查三個正式容器）：
```powershell
cd $env:SystemRoot\Temp
python -I -B E:\自我成長股票分析\evidence\2026-11-05_institutional_pit\verifier\verify_review_package.py `
  --zip E:\自我成長股票分析\data\reports\PIT_institutional_review.zip --repo E:\自我成長股票分析 --commit 300e909daeb426b3c1cc49f6711e28d4794ba550 `
  --integ E:\aqt-integ-pit2 --old-integ E:\aqt-integ --integ-head 847a4457798541acfa3126255f3ba088c805075a `
  --prod-before E:\自我成長股票分析\evidence\2026-11-05_institutional_pit\isolation\prod_containers_before.txt `
  --expect-pit 401 --expect-integ 484 --out $env:TEMP\v.txt --list $env:TEMP\l.txt
# 預期：結尾 "SUMMARY: ALL CHECKS PASSED"，結束碼 0；zip SHA-256 為 a8a86d22a30e457aa7fdd59e8d5b6e1a8506599bc460723863097f1f412b9835
```
測試（需 Docker Desktop；**每次執行請用自己的 compose 專案名稱**，例如 `docker compose -p myreview-1 …`，跑完 `docker compose -p myreview-1 --profile test down`；**不要**使用專案 `aqt`，也不要同時跑兩個共用同一專案的測試）：
```powershell
cd backend
$env:AQT_IMAGE = "aqt-backend:review"; $env:POSTGRES_PASSWORD = "任意用完即丟的值"
docker compose -p myreview-1 --profile test run --rm --build test python -m pytest -q
# 預期：401 passed，0 failed，0 skipped（約 5.5 分鐘）；另測 PYTHONHASHSEED=0、1、15、39（各用自己的專案名稱）
cd E:/aqt-integ-pit2/backend                             # 需要 ..\.env（由 .env.example 複製）
docker compose -p myreview-2 --profile test run --rm --build test python -m pytest -q
# 預期：484 passed，0 failed，0 skipped（約 9 分鐘）
```
變異檢查（我做過；審查者可重做）：marker 拿掉 `fetched_at <= decision_at`；quality view 拿掉 `effective_at <= known_at`；指紋讀到 cutoff 之後的旗標。預期各有測試失敗。

## 5. 審查者不需要、也不應該做的事
推送、合併、套用 migration、連正式資料庫、重啟或重建正式容器、執行 rehearsal2b 或 no-cache main 映像重建、套用資料庫角色或函式、刪除任何工作樹。需要這些時請回到討論串，由使用者另行核准。
