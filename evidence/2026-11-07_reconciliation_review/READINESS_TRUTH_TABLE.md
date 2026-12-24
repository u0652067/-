# readiness 真值表（拋棄式資料庫，合成資料；由測試產生並由 verifier 重新檢查）

結束日 = 回測最後讀到的日期；最後一個結束日是「已檢查視窗之後」的一天。`technical_ready_through` 為空代表任何結束日都不可用。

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
