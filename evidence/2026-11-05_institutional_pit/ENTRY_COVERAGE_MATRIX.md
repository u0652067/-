# 入口覆蓋矩陣

Guard 檔案：`backend/aqt/capability.py`（單一來源）。安裝點：`aqt/db.py` 匯入時，在 SQLAlchemy `Engine` 類別掛 `before_cursor_execute`，所以這個行程的每個查詢都會經過。

**判定規則：** SQL 提到三張表時，研究入口內一律拒絕；其他情況要持有涵蓋該表的 capability，否則拒絕。沒有標記的程式也一樣被拒絕。

| 入口 | 呼叫鏈 | 三表結果 | 直接呼叫測試 | 狀態 |
|---|---|---|---|---|
| 回測 | `run_backtest` → `@guarded Backtester.run` → 策略 → SQL → 監聽器 | 全部拒絕 | `test_backtest_entry_refuses` | 已接 |
| 樣本外 | `@guarded evaluation.out_of_sample` | 全部拒絕 | `test_evaluation_entries_refuse[out_of_sample-*]` | 已接 |
| Walk-forward | `@guarded evaluation.walk_forward` | 全部拒絕 | `test_evaluation_entries_refuse[walk_forward-*]` | 已接 |
| `run_and_save`、`dry_run.main` | `@guarded`；監聽器預設拒絕 | 標記已驗證；預設拒絕另有測試 | `test_every_entry_point_is_guarded` | 已接，未逐表直接呼叫 |
| CLI `backtest`、`evaluate` | 經由上列函式 | 未單獨測 | 無 | 間接 |
| `DataView` | `@guarded` 方法 → 監聽器；`stored_dataset` 直接拒絕 | 全部拒絕 | `test_dataview_refuses_direct_and_indirect_reads` | 已接 |
| 選股 | `@guarded build_universe` | 全部拒絕 | `test_selection_entry_refuses` | 已接 |
| 掃描器 | 沒有這種程式 | — | `test_no_scanner_exists_yet_outside_the_guard` | 不存在 |
| 因子研究（PR #8） | `factors.run_study`（未改、未標記）→ SQL → 監聽器 | 全部拒絕 | `test_factor_study_entry_refuses_without_any_patch`（整合） | **整合中已驗證**，PR #8 本身未修改 |
| PR #8 其他模組 | `regimes`、`registry`、`promotion`、`research_run` | 原始碼沒有這些表 | `test_pr8_modules_import_and_do_not_mention_the_tables`（整合） | **整合中已驗證** |
| Repository | `pipeline.ingest_daily` 持 `INGEST` → `repo.upsert_*` | 直接呼叫全部拒絕 | `test_repository_direct_write_refuses` | 已接 |
| 品質 | `run_daily_update` 持 `AUDIT_ONLY` → `check_institutional` | 直接呼叫拒絕 | `test_quality_direct_call_refuses` | 已接 |
| 完整性 | CLI 持 `AUDIT_ONLY` → `run_integrity_check` | 直接呼叫拒絕 | `test_integrity_direct_call_refuses` | 已接 |
| API 明細 | `/api/stocks/{code}/institutional` | 預設 403；`purpose=display` 持 `DISPLAY`，回應帶 `pit_warning` | `test_api_institutional_refuses_by_default_and_labels_display` | 已接，行為改變 |
| API 覆蓋 | `/api/data/coverage` 持 `OPERATIONS_METADATA` | 只回傳日期範圍與筆數 | `test_api_coverage_exposes_only_range_and_count` | 已接 |
| 其他任何程式 | 不持 capability | 全部拒絕 | `test_any_query_without_a_capability_refuses` | 預設拒絕 |
| 研究中持有 capability | `research_guard` 優先 | 全部拒絕 | `test_research_refuses_even_with_a_capability` | 已接 |
| Capability 範圍 | `DISPLAY` 等只開自己的表 | 其他表拒絕 | `test_a_capability_opens_only_its_own_tables` | 已接 |
| 沒有繞過的模組 | 掃描整個 `aqt/` | 只有名單內模組提到這些表 | `test_only_the_named_operational_modules_mention_the_tables` | 已接 |
| 純技術回測 | `MaTrendMomentum` | 正常 | `test_pure_technical_backtest_still_runs`、`test_technical_views_are_unchanged` | 正常 |
| 維運 | CLI `integrity-check`、排程、回補 | 正常 | `test_operations_keep_working_through_their_capability`、既有測試 | 正常 |
| PR #7 `table_audit` | 整合時 `@audit_only` → `audit_tables` | 稽核允許；研究內拒絕 | `test_table_audit_entry_is_allowed_and_refused_in_research`（整合） | 只在整合驗證，**PR #7 未修改** |
| PR #9 `reconcile.py` | 整合時 `@audit_only` → `verify_daily_job` | 稽核允許；研究內拒絕 | `test_reconcile_audit_entry_is_allowed_and_refused_in_research`（整合） | 只在整合驗證，**PR #9 未修改** |
| AUDIT_ONLY 不得進研究 | `AuditOnly` 不透明載體；`@guarded` 拒絕它當參數 | 拒絕 | `test_audit_result_cannot_be_opened_in_research`、`test_audit_result_cannot_be_passed_to_a_research_entry`、`test_research_entry_given_an_audit_result_is_refused`、`test_audit_only_cannot_be_used_inside_research` | 已接 |

## 守門的限制
- 比對的是 SQL 文字裡的資料表名。透過資料庫 view、函式、動態 SQL 的 `EXECUTE` 查詢，文字裡沒有表名時擋不到。目前程式沒有這種用法，資料庫也沒有這類 view。
- 只保護經過這個程式的連線。`psql`、`pg_dump` 不經過它。
- capability 是程式內的約定，不是資料庫權限。寫程式的人可以自己加一個 `with capability(...)`，靠程式審查擋。
- 正式環境沒有部署，這些都只在未合併的本機分支。
- `AuditOnly` 只保護裝在載體裡的結果。值被取出成普通物件後無法追蹤。`quality`、`integrity`、`reconcile` 目前回傳普通 dict，沒有裝進載體；防線是 `test_research_code_does_not_import_audit_modules`，禁止研究程式匯入這些模組。
