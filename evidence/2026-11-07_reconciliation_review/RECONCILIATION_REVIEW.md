# 殘留 RUNNING 工作的 reconciliation 審查包（2026-11-07）

**狀態：正式庫的 2026-11-02 殘留 RUNNING 工作（job 2065）：整合工作樹的 reconciliation 與 readiness 行為已在拋棄式資料庫通過測試，等待獨立審查；正式庫尚未 reconciliation（未授權）。**
這份文件只描述證據。**沒有寫入正式資料庫，沒有套用任何 migration，沒有重建或重啟正式容器，沒有推送或合併。** 正式庫仍是 `0003`，沒有 `job_reconciliations`，`job_runs` 第 2065 列仍是 RUNNING。

## 1. 事件識別（來源：2026-11-05 對正式庫唯讀執行的 `reconcile-job`，本輪沒有再查正式庫）
| 項目 | 值 |
|---|---|
| 工作 | `job_runs.id = 2065`，`daily_update`，資料日 `2026-11-02` |
| 狀態 | `RUNNING`（沒有 `finished_at`，`result` 為空 `{}`） |
| 開始時間 | 2026-11-02 22:15:00.198818+08:00 |
| 同日其他工作 | `2063` SUCCESS 17:45:00–17:45:53；`2065` RUNNING 22:15:00–（未結束） |
| 原因（更正過） | 我在 2026-11-02 22:15:34（台北）執行 `start.ps1` 替換 scheduler 容器；該工作 22:15:00 開始、正在執行。**不是** Docker Desktop 被關閉（先前文件寫錯，已在 `MIGRATION_PLAN_0004_0005.md` 第 7 節更正）。見 `job_2065/original/JOB_2065_INCIDENT.md`、`scheduler_log_excerpt.txt` |
| 查核方法版本 | `2026-11-05.2`；原始輸出 `job_2065/original/verify_job_2065_production_readonly.json`（SHA-256 `14f770350423c8be…`）；整理後的識別與範圍 `job_2065/derived/identity_and_scope.json` |

## 2. 影響的資料集（8 個，工作自己存下的原始回應）
| 資料集 | raw_payload_id | 抓取時間 | HTTP／解析／雜湊 | 回應筆數 | 資料庫筆數 | 來自這份回應 | 數值差異 | 回應 sha256 |
|---|---|---|---|---:|---:|---:|---:|---|
| `twse_quotes` | 15731 | 22:15:05 | 200／OK／雜湊相符 | 1,389 | 1,389 | 1,389 | 0 | `cbc2b3de76ac…` |
| `tpex_quotes` | 15732 | 22:15:08 | 200／OK／雜湊相符 | 1,018 | 1,018 | 1,018 | 0 | `9254488946fd…` |
| `twse_institutional` | 15733 | 22:15:10 | 200／OK／雜湊相符 | 1,343 | 1,343 | 1,343 | 0 | `e106ef295d33…` |
| `tpex_institutional` | 15736 | 22:15:22 | 200／OK／雜湊相符 | 884 | 884 | 884 | 0 | `0c5f25ed0395…` |
| `twse_margin` | 15734 | 22:15:15 | 200／OK／雜湊相符 | 1,305 | 1,305 | 1,305 | 0 | `7c020dfb4d26…` |
| `tpex_margin` | 15737 | 22:15:26 | 200／OK／雜湊相符 | 919 | 919 | 919 | 0 | `da87c62ba86d…` |
| `twse_valuation` | 15735 | 22:15:20 | 200／OK／雜湊相符 | 1,088 | 1,088 | 1,088 | 0 | `f71d4b042636…` |
| `tpex_valuation` | 15738 | 22:15:30 | 200／OK／雜湊相符 | 892 | 892 | 892 | 0 | `0280dfba3183…` |

合計 **8,838** 列逐列比對，**8,838** 列相符；回應有而資料庫沒有 0 列，資料庫有而回應沒有 0 列，回應內與資料庫內的重複都是 0。8 份回應的雜湊與磁碟上原始檔案的雜湊相同（`job_2065/original/raw_disk_mirror_sha256.txt`）。

## 3. 實際寫入範圍（依 `raw_payload_id` 反查，不是推測）
payload id 15730, 15731, 15732, 15733, 15734, 15735, 15736, 15737, 15738：

| 表 | 列數 |
|---|---:|
| `daily_prices` | 2,407 |
| `institutional_trades` | 2,227 |
| `margin_trades` | 2,224 |
| `valuations` | 1,980 |
| `market_indices` | 267 |
| `corporate_actions` | 1 |
| `financial_statements`、`monthly_revenues`、`trading_restrictions` | 0 |

另有 22:15:37 的品質問題 5 筆（與 17:45 那 5 筆內容相同，同一天 10 筆；`save_issues` 每次重跑都新增，不是這次中斷造成；全部已分類，不阻擋回測）。工作在寫完品質問題後被中斷，沒執行到的是重算指標、股票池、安全模式檢查：前兩者的輸入沒變（行情與本益比回應與 17:45 成功工作相同，17:45 算出的 2,353 筆技術指標仍然正確），隔日工作已成功。**沒有新增 securities。**

**這個查核不證明什麼（要分開看）：** 它證明「資料庫裡的列 = 這個工作自己存下的回應」。法人資料在 17:45 與 22:15 之間被修訂（41 檔、145 個欄位值）：22:15 的版本覆蓋了 17:45 的版本。那是另一個問題（法人／融資券／估值三張表不得用於研究，見 PIT 審查包），reconciliation 不能、也不聲稱解決它。

## 4. 完整性查核的 SQL 與程式，以及可重現的輸出
- 程式：`code/backend/aqt/data/reconcile.py`（`verify_daily_job`、`record`）、`code/backend/aqt/data/integrity.py`（讀取結果、`technical_ready_through`）。每一條 SQL 的檔案與行號：`code/sql_listing.txt`（verifier 從 git 重新產生並比對）。
- 重現（唯讀，可在任何 schema 執行）：`python -m aqt.cli reconcile-job --job-id 2065 --out <檔案> --rows-out <csv>`。
- **獨立重算**：verifier 重新讀 `job_2065_row_by_row.csv`（8 欄、8,838 列），把型別還原後重新計算 `rows_sha256`，與 JSON 裡的 `890b9b6880381397…` 比對；各資料集的列數與 JSON 相加比對。
- 沙箱重現（合成資料，與正式程式相同的程式路徑）：`sandbox/sandbox_job_identity_and_scope.json`。

## 5. 資料模型與程式差異（`code/diff_main_to_integration.patch` 是對 main 的完整差異）
- **`job_reconciliations`**（migration `0005a`，**未套用到任何正式庫**）：`id`、`job_run_id`（外鍵 `job_runs`）、`outcome`（`DATA_COMPLETE`／`DATA_INCOMPLETE`）、`reason`、`method`、`method_version`、`verified_at`、`evidence`（JSONB）、`evidence_sha256`、`executed_by`、`reconciled_at`。唯一鍵 `(job_run_id, evidence_sha256)`；`BEFORE UPDATE OR DELETE` 列觸發器與 `BEFORE TRUNCATE` 陳述觸發器（`aqt_forbid_change`）。
- **`reconcile.record`**：驗證（唯讀）→ 一個 `INSERT`。本輪的整合修補 5：**一個工作只記一次**（第二次明確拒絕、不寫入、同時執行也只成功一次），並且 `record` 是稽核服務（研究內被拒絕）。
- **`integrity.py`**：RUNNING 的工作只有在**該工作**有 `DATA_COMPLETE` 紀錄時才從缺口移除；`technical_ready_through` 讓問題日之前的視窗保持可用；`engine.check_readiness` 檢查回測結束日。
- 整合修補紀錄（PR #9 本身沒有被改）：`4d11b6e`、`939c3be`、`847a445`、`067a3e6`、`46d12e0`（修補 5）、`c178f3c`（修補 5b）；細節見 `code/diff_main_to_integration.patch` 與整合 commit 紀錄。

## 6. append-only：逐項證據（拋棄式資料庫；`sandbox/`）
| 要求 | 證據 | 結果 |
|---|---|---|
| 新建一筆不可變紀錄，保留原因、操作者、查核時間、方法、資料範圍、結果、證據雜湊 | `reconciliation_row.json`、`test_a_reconciliation_adds_exactly_one_immutable_row_and_changes_no_other_table`；`evidence_sha256` 由資料庫裡存的證據重新計算並相符 | 通過 |
| 不改變其他資料 | `before_after_table_audit.json`：`table_audit` 對 45 張表比對列數與內容雜湊，**只有 `job_reconciliations` 改變（0 → 1 列）** | 通過 |
| 只發出 SELECT 與一個 INSERT | `sql_issued_by_record.json`：INSERT 1, SELECT 47, SET 1；沒有 UPDATE／DELETE／TRUNCATE／DDL | 通過 |
| `reconcile.py` 無法表達 UPDATE／DELETE | 原始碼掃描：SQL 字串中沒有 UPDATE／DELETE／TRUNCATE／ALTER／DROP；只有一個 `INSERT INTO job_reconciliations` | 通過 |
| 資料庫拒絕修改既有稽核紀錄 | `rejected_modification_attempts.json`（下表，資料庫自己的訊息） | 全部被拒絕 |
| 觸發器清單 | `trigger_inventory.json`：有觸發器的表 `account_settings_history`, `backtest_run_invalidations`, `backtest_runs`, `backtest_trades`, `cash_ledger`, `factor_studies`, `fills`, `job_reconciliations`, `order_events`, `orders`, `raw_payloads`, `reviews`, `strategy_stage_changes`, `strategy_versions`, `trade_decisions` | — |

被拒絕的嘗試：

| 表 | 陳述 | 資料庫訊息 |
|---|---|---|
| `job_reconciliations` | `UPDATE job_reconciliations SET outcome='DATA_INCOMPLETE'` | table job_reconciliations is append-only: UPDATE is not allowed |
| `job_reconciliations` | `UPDATE job_reconciliations SET reason='x'` | table job_reconciliations is append-only: UPDATE is not allowed |
| `job_reconciliations` | `DELETE FROM job_reconciliations` | table job_reconciliations is append-only: DELETE is not allowed |
| `job_reconciliations` | `TRUNCATE job_reconciliations` | table job_reconciliations is append-only: TRUNCATE is not allowed |
| `raw_payloads` | `UPDATE raw_payloads SET content_gz='\x01'` | raw payload content is immutable |
| `raw_payloads` | `DELETE FROM raw_payloads` | raw_payloads rows cannot be deleted |
| `raw_payloads` | `TRUNCATE raw_payloads` | cannot truncate a table referenced in a foreign key constraint |

**誠實的發現：`job_runs` 沒有觸發器。** 對它的 `UPDATE` 資料庫會接受（測試在可回復的交易裡證明了這一點）。所以「reconciliation 不改 `job_runs`」靠的是程式與測試（語句記錄、原始碼掃描、前後逐表比對），**不是**資料庫權限。要讓資料庫本身擋住，需要另外的 migration（觸發器或權限），這一輪沒有做、也沒有授權。`raw_payloads` 的 `TRUNCATE` 被拒絕是因為有外鍵參照，不是因為觸發器。

## 7. readiness 真值表（`READINESS_TRUTH_TABLE.md`，9 種情況）
| 情況 | 狀態 | `technical_backtest_ready` | `technical_ready_through` | quality | 各結束日是否可回測 |
|---|---|---|---|---|---|
| `A_no_stuck_job` | every day finished SUCCESS | True | 2024-01-08 | CLEAN | 2024-01-02：可, 2024-01-04：可, 2024-01-05：可, 2024-01-08：可, 2024-01-09：不可 |
| `B_deployment_killed_job_data_complete_not_reconciled` | job left RUNNING, data is in fact complete, nobody reconciled yet | False | 2024-01-04 | CLEAN | 2024-01-02：可, 2024-01-04：可, 2024-01-05：不可, 2024-01-08：不可 |
| `C_reconciled_data_complete` | the same job, then a DATA_COMPLETE reconciliation | True | 2024-01-08 | CLEAN | 2024-01-02：可, 2024-01-04：可, 2024-01-05：可, 2024-01-08：可, 2024-01-09：不可 |
| `D_stuck_and_data_missing_not_reconciled` | job RUNNING and one dataset of that day is missing | False | None | CLEAN | 2024-01-02：不可, 2024-01-04：不可, 2024-01-05：不可, 2024-01-08：不可 |
| `E_reconciled_but_incomplete` | job RUNNING, dataset missing, reconciliation says DATA_INCOMPLETE | False | None | CLEAN | 2024-01-02：不可, 2024-01-04：不可, 2024-01-05：不可, 2024-01-08：不可 |
| `F_reconciled_complete_then_data_lost` | DATA_COMPLETE recorded, then a dataset of that day disappears | False | None | CLEAN | 2024-01-02：不可, 2024-01-04：不可, 2024-01-05：不可, 2024-01-08：不可 |
| `G_reconciled_complete_then_unclassified_quality_failure` | DATA_COMPLETE recorded, then an unclassified ERROR flag on that day | False | None | UNREVIEWED | 2024-01-02：不可, 2024-01-04：不可, 2024-01-05：不可, 2024-01-08：不可 |
| `H_reconciled_then_a_new_job_is_stuck_on_the_same_day` | DATA_COMPLETE recorded, then another run of that day is killed | False | 2024-01-04 | CLEAN | 2024-01-02：可, 2024-01-04：可, 2024-01-05：不可, 2024-01-08：不可 |
| `I_two_stuck_jobs_only_the_later_day_reconciled` | stuck on day 2 and day 3; only day 3 reconciled | False | 2024-01-03 | CLEAN | 2024-01-02：可, 2024-01-04：不可, 2024-01-05：不可, 2024-01-08：不可 |

規則：已正式核對且有成功 reconciliation 的日期可用；RUNNING 未 reconciliation、reconciliation 為 `DATA_INCOMPLETE`、資料缺漏、品質未分類，或結束日晚於已檢查視窗，一律不可用；部署中斷（`B`）與資料其實完整但未 reconciliation 是同一件事；`C` reconciliation 完成後可用；`F`、`G` 事後資料缺漏或品質失敗重新不可用；`H` 同日又出現新的殘留工作成為缺口；`I` 兩個殘留工作只核對一個，只放行到較早的問題日之前。

## 8. 入口、排程與重複執行
- **指令列**（`tests/test_reconciliation_review.py::test_the_command_line_refuses_a_second_record_and_the_read_only_path_writes_nothing`、`tests/test_integration_cli_entries.py`）：唯讀路徑（沒有 `--record`）重複執行前後逐表比對相同；`--record` 寫一列；第二次（同操作者或不同操作者）`reconcile-job refused: job N was already reconciled by reconciliation #…`，結束碼非 0，沒有寫入；對不是 stuck 的工作也同樣明確拒絕；`--ledger` 只寫檔案，重複寫入有雜湊鏈，**永遠不會讓任何日期可用**。
- **排程器、API、管線不匯入 reconciliation 模組**（AST 掃描：只有 `aqt/cli.py`），所以不會自動執行、也不會靜默修正原工作狀態或擴大可用日期。
- **重複執行**：第二次 `record` 被明確拒絕，即使期間資料被弄壞（`test_a_second_record_cannot_contradict_the_first_even_when_the_data_changed_in_between`：不寫入矛盾的 `DATA_INCOMPLETE`，改由覆蓋檢查讓日期不可用）；兩個同時執行只有一個成功（`concurrent_record_outcome.json`）。
- **限制**：第一次紀錄若是 `DATA_INCOMPLETE`，這個版本沒有「取代」的程序；要另外設計並核准。

## 9. 隔離與正式容器
- 每個測試目標用自己的 compose 專案與自己的測試資料庫容器，跑完 `down`：定向取證（`sandbox/sandbox_test_output.txt`，專案 `aqtiso-recon-ev`，**64 passed**）與五個種子的矩陣（`matrix/`，專案 `aqtiso-integ-<種子>`）。沒有使用 `aqt-testdb-1`、沒有使用專案 `aqt`、沒有碰任何既有 testdb。
- 前後表計數與內容雜湊：`sandbox/before_after_table_audit.json`（每張表的 rows 與 content_hash）。
- 正式 `aqt-db-1`、`aqt-api-1`、`aqt-scheduler-1`：`isolation/prod_containers_before.txt` 與 `prod_containers_after.txt` 的容器 ID、啟動時間、重啟次數、映像、狀態逐項相同；verifier 也當場用唯讀 `docker inspect` 再比一次。
- 先前的 deadlock 事故與清理證據原樣保留：`isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md`。

## 10. 測試總數
| 範圍 | 結果 |
|---|---|
| 整合工作樹（`E:/aqt-integ-pit2`）五個種子（未設定／0／1／15／39，各自獨立專案） | 每次 **545 passed** |
| 定向取證（reconciliation、append-only、稽核觸發器、整合 CLI 入口） | 64 passed |
| PIT 分支 | 438 passed（上一輪結果，commit `96f0c06`；本輪沒有改 PIT 的程式或測試） |

## 11. 沒有證明的事，以及仍然未授權的動作
- 沒有在正式庫做任何事：`0005a` 未套用，job 2065 沒有 reconciliation，readiness 沒有改變（正式庫的截止日含 11-02 以後的檢查仍然是未就緒）。寫入需要你另外核准 PR #9、migration 與時間窗，之後用 `reconcile-job --job-id 2065 --record --reason … --by …`（寫入時會重新驗證一次）。
- `job_runs` 沒有資料庫層的保護（見第 6 節）。
- 整合修補（含本輪的修補 5、5b）還不是任何 PR 的 commit；PR #9 本身沒有被修改。
- 沒有執行 `rehearsal2b`、no-cache 映像重建、部署；沒有用真實資料庫角色驗證；沒有再查正式庫（證據是 2026-11-05 的唯讀輸出）。
- 推送、合併、migration、正式庫寫入、重啟、部署、清理工作樹：全部仍需你另行核准。

## 12. 如何重查
```powershell
python -I -B evidence\2026-11-07_reconciliation_review\verifier\verify_reconciliation_package.py --zip data\reports\RECONCILIATION_review.zip --repo . ...   # 完整參數見 REVIEW_STATUS.md
```
