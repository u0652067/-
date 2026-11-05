# PR #9 審查說明

## 目前狀態
| 項目 | 狀態 |
|---|---|
| 暫行檔案證據 | **完成**：查核輸出、逐列比對、雜湊鏈 ledger |
| 正式資料庫 reconciliation | **未完成，未授權**：`job_reconciliations` 不存在，沒有寫入 |
| 正式庫 `job_runs` 第 2065 列 | 未修改，維持 RUNNING |
| 正式庫 readiness | 未修改，截止在 2026-10-31 |

ledger 寫入不等於 reconciliation 完成。它不會讓任何日期變成可用。

## 重現 job 2065 查核（唯讀）
```powershell
$env:AQT_IMAGE = 'aqt-backend:pr-<本 PR commit 前 12 碼>'
docker compose run --rm --no-deps api python -m aqt.cli reconcile-job --job-id 2065 --out /data/reports/verify.json --rows-out /data/reports/rows.csv
```
- 在 `SET TRANSACTION READ ONLY` 內執行，可在 0003 上跑，不需要 migration。
- `docker compose run --no-deps` 開一次性容器，不影響正式 api、scheduler。
- 不帶 `--record`、不帶 `--ledger` 時不寫任何資料表或 ledger。
- 查核時間、資料庫新寫入可能讓 `verified_at`、`next_trading_day_success` 不同，所以 `evidence_sha256` 不會逐次相同；`rows_sha256` 在資料不變時相同。

## 比對結果
- 逐列：`job_2065_row_by_row.csv`，8,838 列全部 `match=True`。每列含資料集、代號、回應 ID、資料列來源 ID、比對欄位數、兩邊的列雜湊。
- `rows_sha256`：`890b9b68803813978da5f7d1bdce5886860cc4ca9b7536d975fb807cb0e573b8`
- 定位：`verify_job_2065_production_readonly.json` 的 `datasets[]` 有 `raw_payload_id`、`source`、`url`、`request_params`、`fetched_at`、`sha256`、`gz_bytes`。
- 第二份副本：`raw_disk_mirror_sha256.txt` 是 `data/raw/` 磁碟副本解壓後重算的 sha256，與資料庫 `raw_payloads.sha256` 比對。

列雜湊是逐欄正規化後計算，只含兩邊都有、且不是 `code`、`name`、`market`、`trade_date`、`source`、`note` 的欄位。

## ledger 設計
檔案：`reconciliation_ledger.jsonl`，一行一筆。

| 欄位 | 內容 |
|---|---|
| `entry_id` | 隨機 UUID，不可變識別（第 2 筆起） |
| `seq` | 連續序號 |
| `prev_entry_sha256` | 前一筆內容雜湊 |
| `entry_sha256` | 本筆內容雜湊（第 2 筆起） |
| `status` | `INTERIM_FILE_EVIDENCE_NOT_A_DATABASE_RECONCILIATION` |
| `operator`、`tool_commit` | 寫入者、工具版本 |
| `verified_at`、`recorded_at` | 查核時間、寫入時間 |
| `method`、`method_version` | 方法全文、版本 |
| `reason`、`outcome` | 原因、結果 |
| `rows_compared`、`rows_matching`、`rows_sha256`、`evidence_sha256` | 結果摘要與雜湊 |

**可偵測：** `reconcile-ledger-verify` 會報錯，`ledger_append` 也拒絕接在壞掉的鏈後面。

| 情況 | 測試 |
|---|---|
| 中間列遭修改 | `test_ledger_rejects_a_modified_middle_entry` |
| 列遭刪除 | `test_ledger_rejects_a_deleted_entry` |
| 前一雜湊錯誤 | `test_ledger_rejects_a_wrong_previous_hash` |
| 重複 entry_id | `test_ledger_rejects_a_duplicate_entry_id` |
| 不合法狀態 | `test_ledger_rejects_an_illegal_status`（4 種值） |
| 不合法結果、舊格式夾在中間 | `test_ledger_rejects_an_illegal_outcome_and_a_legacy_entry_after_the_first_line` |

「狀態轉換」的定義：檔案 ledger 只有一種合法狀態 `INTERIM_FILE_EVIDENCE_NOT_A_DATABASE_RECONCILIATION`，任何其他狀態都拒絕，檔案不能宣稱自己是正式對帳。`DATA_INCOMPLETE` 與 `DATA_COMPLETE` 之間互換不算非法：重新查核可以改變結論，而舊紀錄保留。

**偵測不到：**
- 砍掉尾端幾筆：剩下的鏈仍然合法，要和 git 歷史裡的 head 雜湊比對。
- 整份重算偽造：沒有金鑰，有寫入權限的人可以重建整條鏈。防竄改靠 git 歷史與外部保存的 head。目前 head：`28596d8f15645d2e9122bed32446f15026745f609ffeaf2e7ef47cb099c5a099`。

第 1 筆是舊格式，沒有 `entry_id`、`entry_sha256`、`method_version`、`tool_commit`。它是只能新增的紀錄，所以不改寫；第 2 筆以新格式接在它後面，補齊這些欄位，並使用較新的查核方法。

## readiness 規則
| 條件 | 結果 |
|---|---|
| 結束日不晚於 `technical_ready_through` | 可用 |
| 結束日晚於它 | 不可用 |
| 全窗無缺口 | `technical_ready_through` = 檢查窗終點 |
| 只有特定日期的工作問題 | `technical_ready_through` = 第一個問題日前一天 |
| 其他缺口或品質未審 | `technical_ready_through` = 無，全部不可用 |
| 結束日晚於已檢查窗 | 不可用（本 PR 補上的漏洞） |
| 財報 | 不受影響，`fundamental_backtest_ready=false` |

### 2026-11-05 查詢結果（正式庫，唯讀）
| 日期 | `daily_update` 最新狀態 | 工作 ID |
|---|---|---|
| 2026-10-28 | SUCCESS | 2060 |
| 2026-10-29 | SUCCESS | 2061 |
| 2026-10-30 | SUCCESS | 2062 |
| 2026-11-02 | **RUNNING** | 2065 |
| 2026-11-03 | SUCCESS | 2069 |
| 2026-11-04 | SUCCESS | 2071 |

全庫 RUNNING 只有這一筆。正式庫 readiness：`window=2019-01-01..2026-10-31`、`technical_backtest_ready=true`、`fundamental_backtest_ready=false`。

### 日期可用性
| 情境 | 可用 | 不可用 |
|---|---|---|
| **現在（正式庫）** | 結束日 <= 2026-10-31 | 其餘，因為尚未檢查 |
| PR #9 合併、`integrity-check` 到 11-04、**沒有**資料庫紀錄 | 結束日 <= 2026-11-01 | 結束日 >= 2026-11-02，包含資料完整的 11-03、11-04 |
| 同上，寫入 `DATA_COMPLETE` 後 | 結束日 <= 2026-11-04 | 更晚的日期 |

11-03、11-04 雖然工作成功，仍不可用，因為回測會連續讀過 11-02。這是刻意的。

### 沙箱實測（完整複本，`sandbox_reconcile_log.txt`）
| 階段 | `technical_backtest_ready` | `technical_ready_through` |
|---|---|---|
| 紀錄前 | false | 2026-11-01 |
| 紀錄後 | true | 2026-11-04 |

紀錄前，結束於 10-30 的回測成功，結束於 11-03 的回測被 `DataNotReady` 拒絕。

## 測試對照
| 要求 | 測試 |
|---|---|
| 沒有正式 reconciliation 不得誤標 | `test_deployment_interrupted_job_keeps_backtests_unavailable_until_reconciled`、`test_ledger_alone_never_makes_a_date_usable`、`test_killed_job_blocks_the_window_until_reconciled_and_job_runs_is_never_changed` |
| 查核完整才放行 | 同上、`test_incomplete_evidence_cannot_release_the_date`、`test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day`、`test_a_missing_payload_is_incomplete` |
| 截止日 | `test_moving_the_check_forward_does_not_take_readiness_from_an_earlier_window`、`test_readiness_stays_fail_closed_past_the_checked_window`、`test_ready_through_stops_before_the_first_problem_day` |
| ledger | `test_ledger_is_hash_chained_and_detects_edits_removal_and_reordering` |
| 不可修改、唯一 | `test_reconciliation_is_append_only`、`test_same_evidence_cannot_be_recorded_twice` |
| 放行不會讓資料在 known_at 前進入回測 | `test_reconciliation_never_lets_data_in_before_it_was_known` |

事件經過、原子性與 `DATA_COMPLETE` 的證據邊界見 `JOB_2065_INCIDENT.md`。
