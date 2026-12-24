# job_runs 竄改可偵測 — 審查包（2026-11-07）

**狀態：job_runs 竄改可偵測（snapshot＋SHA-256）已在整合工作樹實作並通過拋棄式資料庫測試，等待獨立審查；偵測不是防護，資料庫端方案只是提案（未套用）；job 2065 尚不得視為正式已驗收；正式庫沒有任何改變。**
只描述證據。**沒有推送、沒有合併、沒有套用任何 migration、沒有寫正式資料庫、沒有重建或重啟正式容器、沒有部署、沒有清理工作樹。** 正式庫仍是 `0003`，沒有 `job_reconciliations`，`job_runs` 第 2065 列仍是 RUNNING。
**未關閉的完整性風險：** `job_runs` 沒有資料庫保護，可被直接 UPDATE。本輪補上的是**偵測**；資料庫端防護只是提案。在你重新驗收之前，**job 2065 不得被視為正式已驗收**。

## 1. snapshot 的精確欄位與雜湊契約（`backend/aqt/data/job_snapshot.py`，schema `aqt.job_run_snapshot/1`）
| 欄位 | 內容 | 規則 |
|---|---|---|
| `schema` | `aqt.job_run_snapshot/1` | 固定 |
| `job_run_id` | `job_runs.id` | 必須是正整數（布林、0、空值都拒絕） |
| `job_name` | `job_runs.job_name` | 必須非空字串 |
| `status` | `job_runs.status` | 必須是已知狀態（RUNNING／SUCCESS／PARTIAL／FAILED／SKIPPED） |
| `started_at` | 開始時間 | **必須帶時區**；轉成 UTC，格式 `YYYY-MM-DDTHH:MM:SS.ffffffZ`（永遠含微秒）；缺少或沒有時區 → 拒絕，不猜 |
| `end_state` | `UNFINISHED` 或 `FINISHED` | RUNNING 的 `finished_at` 是空值，空值**不**進雜湊，改以這個列舉表示；非 RUNNING 卻沒有 `finished_at` → 拒絕 |
| `finished_at` | 結束時間 | **只在 `end_state=FINISHED` 時存在**（缺席的欄位不出現在本文，不寫 null），同樣是帶時區的 UTC |
| `data_date` | `params.date` | 必須是合法 ISO 日期 |
| `params`、`result` | JSON 物件 | 空值拒絕；key 排序；NaN 拒絕 |
| `error_sha256` | `error` 文字的 SHA-256 | 只在有錯誤文字時存在（不把文字本身放進去） |
| `dataset_scope` | 八個資料集各一筆 `{dataset, raw_payload_id, payload_sha256}` | 依資料集名稱排序；`raw_payload_id` 必須是整數、sha256 必須是 64 位十六進位；重複資料集 → 拒絕 |
| `datasets_without_payload` | 沒有存下回應的資料集名稱 | 排序；只有名稱，沒有空值 |

- **本文**：`json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)`；**雜湊**：本文 UTF-8 的 SHA-256（小寫十六進位）。證據裡存 `job_run_snapshot` 與 `job_run_snapshot_sha256`，整個證據再被 `evidence_sha256` 綁住，寫入 append-only 的 `job_reconciliations`。
- **不進雜湊**：任何 `job_runs` 上不存在的欄位——**排程識別（schedule identifier）在 `job_runs` 沒有對應欄位**，我沒有偽造；現有的識別是 `job_name + params + started_at（微秒）`。也不含 `verified_at` 與查核者自己的結論。
- **金標準向量**（`tests/test_job_snapshot.py::test_the_hash_contract_is_pinned_by_a_golden_value`）：本文 `sandbox/snapshot_golden.json`，SHA-256 `319a1a21c0eff87e4069e64601a60e24330373a5449d9a7b001508fbca7f1c5a`；verifier 用自己的程式重算。
- 一個真實 reconciliation 的 snapshot（合成資料）：`sandbox/sandbox_snapshot_in_evidence.json`（SHA-256 `eca27098ca77b479…`，八個資料集、不含 null）。

## 2. 使用方式與 fail closed（`integrity.py`、`reconcile.py`）
1. `reconcile.verify_daily_job`／`record`（方法版本 `2026-11-07.3`）：把 snapshot 與雜湊放進證據；job 無法組成合法 snapshot（缺欄位、空值、無時區…）→ `NotReconcilable`，不寫入。
2. `integrity-check`（readiness 發布的來源）**每次**用 reconciliation 之前，從現行 `job_runs` 列與其 payload 重算 snapshot 並比對。狀態：`MATCH`（可用）、`MISMATCH`（不符）、`NO_SNAPSHOT`（舊式紀錄）、`SNAPSHOT_INVALID`（證據內的 snapshot 與它自己的雜湊不符）、`JOB_MISSING`。**只有 `MATCH` 才可能讓該日期放行。**
3. 非 `MATCH` 且結論為 `DATA_COMPLETE`：加一個**有日期的缺口**（`RECONCILIATION_SNAPSHOT_MISMATCH …`），該日不可用、`technical_backtest_ready=false`、`technical_ready_through` 退到該日之前；即使竄改把狀態改成 SUCCESS（該日因此不再出現在 `rerunnable_days`）也一樣擋住。稽核摘要：`reconciliation_audit_summary`（報告 JSON／Markdown 一節、`data_readiness.reconciliation_fail_closed`）。原證據不採用、不覆寫。
4. 沒有 snapshot 的舊式 reconciliation 一律不放行；正式庫沒有 `job_reconciliations`，所以沒有需要升級的舊紀錄。

## 3. 四類竄改測試與 readiness 結果（`TAMPER_RESULTS.md`、`sandbox/sandbox_tamper_*.json`）
| 竄改 | 類別 | 資料庫接受 UPDATE | 偵測狀態 | 不符欄位 | `technical_backtest_ready` | `technical_ready_through` | 各結束日可用 | 被改動的表（竄改本身） | 被改動的表（integrity＋readiness） |
|---|---|---|---|---|---|---|---|---|---|
| `UPDATE job_runs SET status='SUCCESS'`（不補結束時間） | 狀態 | True | `MISMATCH` | （列已無法組成合法 snapshot：the live job row cannot be turned into a snapshot (a SUCCESS） | False | 2024-01-04 | 01-02：可、01-03：可、01-04：可、01-05：不可、01-08：不可 | job_runs | system_state |
| `status='SUCCESS', finished_at=started_at+5min` | 狀態＋時間 | True | `MISMATCH` | end_state, finished_at, status | False | 2024-01-04 | 01-02：可、01-03：可、01-04：可、01-05：不可、01-08：不可 | job_runs | system_state |
| `started_at` +1 微秒 | 時間 | True | `MISMATCH` | started_at | False | 2024-01-04 | 01-02：可、01-03：可、01-04：可、01-05：不可、01-08：不可 | job_runs | system_state |
| 補上 `finished_at`（狀態仍 RUNNING） | 時間 | True | `MISMATCH` | end_state, finished_at | False | 2024-01-04 | 01-02：可、01-03：可、01-04：可、01-05：不可、01-08：不可 | job_runs | system_state |
| `params` 加入 `{"scope":"TWSE_ONLY"}` | 範圍 | True | `MISMATCH` | params | False | 2024-01-04 | 01-02：可、01-03：可、01-04：可、01-05：不可、01-08：不可 | job_runs | system_state |
| `result` 寫入內容 | 範圍／結果 | True | `MISMATCH` | result | False | 2024-01-04 | 01-02：可、01-03：可、01-04：可、01-05：不可、01-08：不可 | job_runs | system_state |
| `params.date` 改成前一個交易日 | 資料日 | True | `MISMATCH` | data_date, params | False | 2024-01-03 | 01-02：可、01-03：可、01-04：不可、01-05：不可、01-08：不可 | job_runs | system_state |
| `job_name='sync_securities'` | 名稱 | True | `MISMATCH` | job_name | False | 2024-01-04 | 01-02：可、01-03：可、01-04：可、01-05：不可、01-08：不可 | job_runs | system_state |
| `error` 寫入文字 | 錯誤文字 | True | `MISMATCH` | error_sha256 | False | 2024-01-04 | 01-02：可、01-03：可、01-04：可、01-05：不可、01-08：不可 | job_runs | system_state |

- 資料庫**接受**所有 UPDATE（`job_runs` 無觸發器——這是已知缺口，不是通過）。偵測在 integrity-check／readiness。
- 未竄改的情況：`MATCH`，`technical_backtest_ready=True`，`technical_ready_through=2024-01-08`。
- 每個竄改測試都比對竄改前、竄改後、integrity＋readiness 之後的全部資料表列數與內容雜湊：竄改本身只改 `job_runs`，integrity＋readiness 只改 `system_state`；`job_reconciliations`、`trade_decisions`、`fills`、`cash_ledger`、`order_events`、`reviews`、`strategy_stage_changes`、`raw_payloads` 完全不變；檢查期間沒有任何 UPDATE／DELETE／TRUNCATE 陳述。
- 突變檢查（`mutation_check.txt`）：把偵測關掉（讓不符的 reconciliation 仍被信任）後，9 個竄改測試與「沒有 snapshot 不放行」測試都失敗。

## 4. 資料庫端長期方案（**提案；未套用到任何資料庫**）
`evidence/JOB_RUNS_DB_PROTECTION_PROPOSAL.md`（`code/evidence/JOB_RUNS_DB_PROTECTION_PROPOSAL.md`）與 `code/backend/ops/proposed_job_runs_lock.sql`。重點：
- `job_runs` 需要狀態轉換：程式只做「INSERT RUNNING」與「一次結束 UPDATE」，所以不能整張 append-only。
- 可鎖定的時機：已離開 RUNNING 的列永遠凍結；身分欄位（id、job_name、started_at、params）永不改變；離開 RUNNING 必須有 `finished_at`；**已有 reconciliation 的 RUNNING 列凍結**；DELETE、TRUNCATE 一律拒絕。
- 方案 A：列觸發器＋TRUNCATE 觸發器；方案 B：append-only `job_run_events` 狀態轉換帳本（雜湊鏈）。含升級、備份與還原驗證、回退（DROP TRIGGER）、既有 RUNNING 工作（job 2065 的處理順序、基線事件標示為「基線，不是原始歷史」）。
- **在拋棄式測試庫的一個永遠回滾的交易內驗證了 SQL 行為**（`sandbox/proposal_job_runs_lock_in_rolled_back_transaction.json`）：正常生命週期允許；8 種違規都被資料庫自己的訊息拒絕；交易後提交的資料庫沒有該觸發器與函式（`NOT_APPLIED=true`）。
- **不假裝的事**：唯一鍵、Python 檢查、snapshot 偵測都不是 `job_runs` 的資料庫保護；資料表擁有者／超級使用者仍能停用觸發器，需要非擁有者應用角色（同 `ops/research_role.sql` 路線，未套用，C3 仍未成立）。

## 5. job 2065 的對應證據（`job_2065/derived/job_2065_snapshot_mapping.json`，來源是 2026-11-05 的唯讀輸出，本輪沒有再查正式庫）
- 原始證據**能**唯一辨識：`job_run_id=2065`、`started_at=2026-11-02T14:15:00.198818Z`（帶時區、微秒）、資料日 `2026-11-02`、狀態 RUNNING、`result={}`、同日唯一的 RUNNING `daily_update`，以及**八個資料集**各自的 `raw_payload_id` 與 sha256（15736, 15737, 15732, 15738, 15733, 15734, 15731, 15735）。
- 原始證據**沒有**：`job_name`、`params`、`finished_at`、`error`、排程識別（error, finished_at, job_name, params, schedule_identifier）。這些**不從舊證據補造、不進 hash**；真正的 snapshot 只能在核准後**記錄當下**從現行 `job_runs` 列產生（`job_name`、`params` 由那一列提供）。
- 因此：舊證據足以唯一辨識這次工作與八個資料集的範圍，但**不足以在事後獨立重建完整 snapshot**；這個限制已寫進部署計畫第 7 節。
- 局部識別雜湊 `4b8f79fb901f662b…` **不是** snapshot 雜湊，只用來顯示識別欄位穩定、與順序無關。

## 6. 測試與隔離
| 範圍 | 結果 |
|---|---|
| 整合工作樹（`E:/aqt-integ-pit2`，commit `cf9aa65`）五個種子（未設定／0／1／15／39，各自獨立 compose 專案與測試資料庫容器） | 每次 **585 passed、1 skipped**（跳過的是 job 2065 證據對照測試：證據目錄不在映像內；它在定向取證中掛載證據目錄後通過） |
| 定向取證（snapshot、提案、reconciliation、append-only、稽核觸發器、整合 CLI 入口；專案 `aqtiso-snap-ev`） | **105 passed** |
| 其中新測試 | `tests/test_job_snapshot.py` 40（canonicalization、金標準、key 順序、時區、欄位遺漏、9 種竄改、舊式紀錄、證據自身被改、job 2065 對照）＋ `tests/test_job_runs_lock_proposal.py` 1 |
| PIT 分支 | 438 passed（上一輪結果，commit `96f0c06`；PIT 程式未改） |

- 每個測試目標用自己的 compose 專案；沒有用 `aqt-testdb-1`、專案 `aqt`、正式資料庫。前後表列數與內容雜湊：`sandbox/*tamper*.json`、`sandbox/sandbox_unchanged_job_usable.json`。
- 正式 `aqt-db-1`／`aqt-api-1`／`aqt-scheduler-1`：`isolation/prod_containers_before.txt`（上一輪審查結束時的快照）與 `prod_containers_after.txt`（本輪結束時）逐項相同；verifier 當場再 `docker inspect` 一次。
- 先前的 61 成員 reconciliation zip（SHA-256 `21a99990fb1975b0…`）、PIT zip（`87d152182a0b4357…`）、deadlock 事故與失敗／中斷的矩陣證據**原樣保留**，verifier 會重新計算它們的 SHA-256。

## 7. 仍然未授權／沒做
推送、合併 PR #7／#8／#9、套用任何 migration（含 `proposed_job_runs_lock.sql`）、正式庫 reconciliation（job 2065）、寫正式資料庫、重建或重啟正式服務、部署、PHASE 3 以後、`rehearsal2b`、no-cache 映像重建、清理任何工作樹、真實資料庫角色驗證。整合修補（含本輪的修補 6）還不是任何 PR 的 commit。
