# 不可變外部 baseline — 審查包（2026-11-07）

**狀態：snapshot 之前的竄改已由「不可變外部 baseline」關閉（對有 baseline 的 job 2065）；沒有 baseline 的新工作一律拒絕；資料庫端防護仍只是提案（未套用）；job 2065 在你重新驗收並核准之前不得視為正式已驗收；正式庫沒有任何改變。**
只描述證據。**沒有推送、沒有合併、沒有套用任何 migration（含兩個 DB 端提案 SQL）、沒有寫正式資料庫、沒有重建或重啟正式容器、沒有部署、沒有清理工作樹。** 正式庫仍是 `0003`，沒有 `job_reconciliations`，`job_runs` 第 2065 列仍是 RUNNING，baseline 比對**尚未**對正式庫執行。

## 0. 這一輪補的缺口，以及仍然沒補的
上一輪的 snapshot 只能偵測 reconciliation **建立之後**的 `job_runs` 竄改；它抓不到「有人在首次 snapshot 之前先改了 job，再把被改過的現況寫成新基準」。
本輪加上**不可變的外部 baseline**：由更早、且在資料庫之外的證據導出，SHA-256 另外釘住，`record` 之前現行資料必須與它逐欄逐雜湊相同。
**仍然沒有的：** 資料庫本身對 `job_runs` 沒有任何保護（提案未套用）；baseline 只涵蓋「有早期外部證據」的工作；snapshot 與 baseline 都是偵測，不是防護。

## 1. 交叉索引（先前的證據全部原樣保留，verifier 重新計算它們的 SHA-256）
| 檔案 | SHA-256 | 內容 |
|---|---|---|
| `data/reports/PIT_institutional_review.zip` | `87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844` | PIT 應用層審查包（第七輪） |
| `data/reports/RECONCILIATION_review.zip` | `21a99990fb1975b044b5964941ef1d2a0952e22c8c0b4f4d6a4a6239e7d41c8d` | reconciliation 審查包（61 成員）：只新增 job_reconciliations、readiness 真值表 |
| `data/reports/RECONCILIATION_SNAPSHOT_review.zip` | `41f6497565b3ecc527a0a390e7f6e8968d3071a40333ca8aca21efe7ee8aeb33` | snapshot 審查包（77 成員）：reconciliation 之後的竄改偵測 |

本包**延伸**snapshot 包（不取代）：snapshot 包的 9 種「reconciliation 之後」竄改測試在本輪全部保留並重跑（`tests/test_job_snapshot.py`，其證據在 `sandbox/sandbox_tamper_*.json`）；
reconciliation 包的 append-only、真值表、一個工作只記一次也都重跑。deadlock 事故、失敗與中斷的矩陣紀錄見先前包與 `isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md`。

## 2. job 2065 的 baseline manifest（`job_2065/original/job_2065_baseline_manifest.json`）
- schema `aqt.job_baseline_manifest/1`；**manifest SHA-256（canonical 本文）`9db3dbb91496ba80d2d819eedc5b4c905cd07545305332cd1b4c9b9d8770c03d`**，已釘在 `aqt/data/job_baseline.py::PINNED_BASELINES[2065]`（檔案本身多一個結尾換行，檔案 SHA-256 為 `4ddb6ac51d64dcd5…`，不是釘住值）。
- 由 `ops/make_job_2065_baseline.py` 從已提交的 2026-11-05 唯讀原始證據逐位元重現（測試 `test_the_job_2065_baseline_is_reproduced_from_the_stored_evidence_and_matches_its_pin`；verifier 另用自己的程式重算）。

| 欄位 | 值 |
|---|---|
| `job` | `{"data_date": "2026-11-02", "end_state": "UNFINISHED", "job_name": "daily_update", "job_run_id": 2065, "params": {"date": "2026-11-02"}, "result": {}, "started_at": "2026-11-02T14:15:00.198818Z", "status": "RUNNING"}` |
| `totals` | rows_compared 8,838、rows_matching 8,838、rows_sha256 `890b9b6880381397…` |
| `written_scope` | payload ids 15730–15738（9 個）；corporate_actions 1, daily_prices 2,407, institutional_trades 2,227, margin_trades 2,224, market_indices 267, valuations 1,980 |
| `capture` | `{"captured_at": "2026-11-05T09:12:15.152331Z", "environment": "production database, read-only, 2026-11-05", "tool": "python -m aqt.cli reconcile-job --job-id 2065 (read-only transaction)", "tool_method_version": "2026-11-05.2"}` |
| `sources`（SHA-256） | `JOB_2065_INCIDENT.md` `db3982042391ffa3…`；`job_2065_row_by_row.csv` `5343d76a5fbb9ae6…`；`raw_disk_mirror_sha256.txt` `1067d9b97a68ceba…`；`verify_job_2065_production_readonly.json` `14f770350423c8be…` |
| `derivations` | end_state；job_name；params（原始證據沒有這幾個欄位，是由證據與程式導出，已逐項寫明依據） |

八個資料集：

| 資料集 | raw_payload_id | 抓取時間（UTC） | 回應筆數 | 資料庫筆數 | 回應 sha256 |
|---|---|---|---:|---:|---|
| `tpex_institutional` | 15736 | 2026-11-02T14:15:22.777939Z | 884 | 884 | `0c5f25ed0395d188…` |
| `tpex_margin` | 15737 | 2026-11-02T14:15:26.602285Z | 919 | 919 | `da87c62ba86d4b2c…` |
| `tpex_quotes` | 15732 | 2026-11-02T14:15:08.430783Z | 1,018 | 1,018 | `9254488946fd477a…` |
| `tpex_valuation` | 15738 | 2026-11-02T14:15:30.799472Z | 892 | 892 | `0280dfba31838ff2…` |
| `twse_institutional` | 15733 | 2026-11-02T14:15:10.225719Z | 1,343 | 1,343 | `e106ef295d33cf0f…` |
| `twse_margin` | 15734 | 2026-11-02T14:15:15.225213Z | 1,305 | 1,305 | `7c020dfb4d264a9d…` |
| `twse_quotes` | 15731 | 2026-11-02T14:15:05.237592Z | 1,389 | 1,389 | `cbc2b3de76acfd08…` |
| `twse_valuation` | 15735 | 2026-11-02T14:15:20.241093Z | 1,088 | 1,088 | `f71d4b0426363909…` |

**誠實標示的導出欄位：** 原始證據沒有 `job_name`、`params`、`finished_at` 欄位。`job_name` 來自 `same_day_jobs`（工具以 `job_name='daily_update'` 篩出）；`params` 是 `{date}`（`daily_update` 只會以此啟動，`pipeline.py`）；`UNFINISHED` 來自 `finished_at` 為 `None`。這三項寫在 manifest 的 `derivations`，沒有假裝是擷取到的。

## 3. 正式執行前的比對與拒絕（`reconcile.record`、`job_baseline.compare`）
順序：重複檢查 → **讀取並驗證 baseline（缺少／沒有釘住值／雜湊不符／schema 或工具版本未知／缺資料集／空值／非 UTC 時間 → 一律拒絕）** → 唯讀驗證現況 → **逐欄逐雜湊比對（共 133 個欄位）** → 任何差異拒絕、不寫入 → 全部相同才把 baseline 嵌進證據並 INSERT。
比對的欄位：job 的全部 snapshot 欄位（id、名稱、狀態、開始時間、結束狀態、資料日、params、result、error）；八個資料集各自的 payload id／sha256／抓取時間／筆數／值差異／ok；總列數與 `rows_sha256`；寫入範圍的 payload ids 與各表列數。
測試逐項證明每一個欄位的改變都出現在差異清單（18 種單一改變，`sandbox/job_2065_baseline_every_field_compared.json`）。
嵌入後 `integrity-check` 也會檢查：缺少 `NO_BASELINE`、無效 `BASELINE_INVALID`、與釘住值不同 `BASELINE_NOT_PINNED`、與 snapshot 不一致 `BASELINE_MISMATCH`，一律 fail closed。

## 4. snapshot 之前的竄改測試結果（`PRE_SNAPSHOT_TAMPER_RESULTS.md`）
| 竄改（baseline 之後、record 之前） | 類別 | record 結果 | 訊息（節錄） | reconciliation 列 | 其他表被改動 | 若只看「現況」的唯讀查核 |
|---|---|---|---|---|---|---|
| `status='FAILED', finished_at=now()` | 狀態 | 拒絕 | job 5 is daily_update/FAILED: only a stuck daily_update… | 0 | 無 | 查核本身就拒絕（job 5 is daily_update/FAILED: only a stu…） |
| `started_at` +1 微秒 | 開始時間 | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.started_… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_COMPLETE` |
| `params.date` 改成前一個交易日 | 資料日 | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.data_dat… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |
| `params` 加入 `{"scope":"TWSE_ONLY"}` | params／範圍 | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.params… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_COMPLETE` |
| `result` 寫入內容 | result | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.result… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_COMPLETE` |
| `job_name='sync_securities'` | 名稱 | 拒絕 | job 5 is sync_securities/RUNNING: only a stuck daily_update… | 0 | 無 | 查核本身就拒絕（job 5 is sync_securities/RUNNING: only a…） |
| `error` 寫入文字 | 錯誤文字 | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.error_sh… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_COMPLETE` |
| 某檔 `close` +1 | 資料集範圍（值） | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: datasets.tws… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |
| 刪除該日全部融資券列 | 資料集範圍（列數） | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: datasets.tpe… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |
| 刪除該日全部本益比列 | 資料集範圍（列數） | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: datasets.tpe… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |
| 刪除一檔行情列 | 資料集範圍（列數） | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: datasets.tws… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |

- 「snapshot 之後」的 9 種竄改測試也保留並全部通過（`sandbox/sandbox_tamper_*.json`）。
- 突變檢查（`mutation_check.txt`）：關掉比對（`compare` 一律回傳無差異）後，snapshot 前竄改測試失敗；測試不是空轉。

## 5. 沒有 baseline 的新工作（fail closed）
- `record` 對沒有釘住 baseline 的工作**一律拒絕**（「第一次看到目前這一列」不構成驗證），不寫入；唯讀 `reconcile-job` 仍可重複執行，但它的輸出**沒有** baseline、也不可被當成 baseline。
- 一筆有完整 snapshot、卻沒有 baseline 的 reconciliation（例如舊工具寫的）在 `integrity-check` 是 `NO_BASELINE`：`technical_backtest_ready=False`、該日不可用。
- **預防流程（提案，未套用）：** 先部署資料庫鎖定觸發器，**之後**才開始的工作才可成為未來 baseline；或由資料庫在生命週期內寫入 append-only、雜湊鏈的 `job_run_events`（`backend/ops/proposed_job_run_events.sql`），只有 START 事件存在於帳本中的工作才合格。兩者都在拋棄式資料庫的**回滾交易**內驗證（`sandbox/proposal_*_in_rolled_back_transaction.json`：鏈由資料庫外重算相符、UPDATE／DELETE／TRUNCATE 事件被拒絕、提交後沒有新物件）。
- **不把 Python snapshot 說成防竄改**：它只偵測 reconciliation 之後；baseline 只覆蓋有早期外部證據的工作；真正的邊界是資料庫端保護。

## 6. DB 端提案的更新（`evidence/JOB_RUNS_DB_PROTECTION_PROPOSAL.md` 第 6 節）
reconciliation 後鎖定**只是補償**，不能取代 baseline；列出 `job_runs` 正常狀態轉換（INSERT RUNNING → 一次結束 UPDATE）、鎖定時機、升級前備份與還原驗證、回退（拆觸發器，事件帳本保留）、以及既有 RUNNING 工作的**人工證據程序**（獨立證據 → 導出 manifest → 先提交 git → 第二位審查者重現 → 程式碼審查加入釘住值 → 才允許記錄；找不到早於變更的獨立證據就無法驗收）。**僅設計與隔離測試，未套用。**

## 7. 測試與隔離
| 範圍 | 結果 |
|---|---|
| 整合工作樹（`E:/aqt-integ-pit2`，commit `7889bbd`）五個種子（未設定／0／1／15／39，各自獨立 compose 專案與測試資料庫容器，掛載 job 2065 證據目錄） | 每次 **608 passed、0 skipped** |
| 定向取證（baseline、snapshot、提案、reconciliation、append-only、稽核觸發器、整合 CLI 入口；專案 `aqtiso-bl-ev`） | **127 passed** |
| PIT 分支 | 438 passed（上一輪結果，commit `96f0c06`；PIT 程式未改） |

沒有使用 `aqt-testdb-1`、專案 `aqt`、正式資料庫。正式容器 `isolation/prod_containers_before.txt`（上一輪審查結束時）與 `prod_containers_after.txt`（本輪結束時）逐項相同，verifier 當場再 `docker inspect`。

## 8. 仍然未授權／沒做
推送、合併 PR #7／#8／#9、套用任何 migration 與兩個提案 SQL、正式庫 reconciliation（job 2065）、寫正式資料庫、重建／重啟／部署、PHASE 3 以後、`rehearsal2b`、no-cache 映像重建、清理任何工作樹、真實資料庫角色驗證。整合修補（含本輪的修補 7）還不是任何 PR 的 commit。
**把 baseline 比對真正跑在正式庫上**（唯讀）也還沒做——它屬於「寫入前再驗證」的步驟，需要你核准 PR #9 與 migration 之後。
