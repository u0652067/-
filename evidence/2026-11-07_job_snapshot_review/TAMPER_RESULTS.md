# 竄改測試結果（拋棄式資料庫，合成資料；每個檔案是測試當下產生的）

每一列：先 DATA_COMPLETE reconciliation，確認可用，再直接 `UPDATE job_runs`；資料庫**接受**（`job_runs` 沒有觸發器），之後 integrity-check／readiness 偵測不符並 fail closed。`reconciliation` 列的內容雜湊在竄改前後相同；`trade_decisions`、`fills`、`cash_ledger`、`order_events`、`reviews`、`strategy_stage_changes`、`raw_payloads`、`job_reconciliations` 的列數與內容雜湊前後相同；integrity-check 與 readiness 發出的陳述沒有 UPDATE／DELETE／TRUNCATE（只有 SELECT 與 readiness 旗標的 INSERT…ON CONFLICT）。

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

未竄改：`MATCH`，`technical_backtest_ready=True`，`technical_ready_through=2024-01-08`，integrity-check 唯一寫入的表是 `system_state`。
還原為原值後再檢查會重新相符（偵測的是目前狀態，不改寫證據）；刪除被外鍵拒絕（`sandbox_job_delete_rejected.json`）；沒有 snapshot 的舊式紀錄 `NO_SNAPSHOT`、不放行；被改過的證據本文 `SNAPSHOT_INVALID`；工作列消失 `JOB_MISSING`；另一個無關工作被改不影響（只比較 reconciliation 所依據的那個工作）。
