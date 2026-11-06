# 入口覆蓋矩陣

Guard 檔案：`backend/aqt/capability.py`（單一來源）。**資料集由 SQLAlchemy 的資料表物件辨識，不比對 SQL 文字**；呼叫鏈與繞過測試見 `ROOT_CAUSE_AND_REPRODUCIBILITY.md` 第 5 節。

| 入口 | 資料存取邊界 | 三表結果 | 直接測試 | 狀態 |
|---|---|---|---|---|
| 回測 `run_backtest`／`Backtester.run` | `@guarded` + 連線層 `before_execute` | 拒絕 | `test_backtest_entry_refuses` | 已封鎖 |
| 樣本外、Walk-forward | `@guarded` | 拒絕 | `test_evaluation_entries_refuse` | 已封鎖 |
| 選股 `build_universe` | `@guarded` | 拒絕 | `test_selection_entry_refuses` | 已封鎖 |
| `DataView` | `@guarded` 方法；`stored_dataset` 直接拒絕 | 拒絕 | `test_dataview_refuses_direct_and_indirect_reads` | 已封鎖 |
| 因子研究（PR #8） | 連線層；整合補丁另加 `@guarded` | 拒絕 | `test_factor_study_entry_refuses`（整合） | 只在整合驗證，PR #8 未修改 |
| 任何**未標記**程式，用 SQLAlchemy 建構讀三表 | 連線層：無 capability 即拒絕 | 拒絕 | `test_any_query_without_a_capability_refuses`、`test_restricted_dataset_is_found_however_the_statement_is_written`（17 種寫法 × 3 表） | 預設拒絕 |
| 研究內的**原生 SQL**（任何文字） | 連線層：無法分類，fail closed | 拒絕 | `test_raw_sql_inside_research_fails_closed_whatever_it_says`（11 種）、`test_other_raw_fragments_inside_research_fail_closed` | 已封鎖 |
| 研究內持有 capability | `research_guard` 優先 | 拒絕 | `test_research_refuses_even_with_a_capability` | 已封鎖 |
| **研究外的原生 SQL** | **不分類** | **不拒絕** | `test_raw_sql_outside_research_is_not_classified__the_documented_residual_gap` | **殘餘缺口，如實記錄** |
| Repository 寫入 | 連線層：需 `INGEST` | 直接呼叫拒絕 | `test_repository_direct_write_refuses` | 已封鎖 |
| 稽核 `quality.check_institutional`、`integrity.run_integrity_check` | `@audit_only` 服務 | 研究外允許、研究內拒絕；只回傳摘要 | `test_quality_check_is_an_audit_service`、`test_integrity_check_is_an_audit_service` | 受控服務 |
| 稽核 `reconcile`、`table_audit`（PR #9、#7） | 整合補丁加 `@audit_only` | 同上 | `test_reconcile_audit_entry_is_allowed_and_refused_in_research`、`test_table_audit_entry_is_allowed_and_refused_in_research`（整合） | 只在整合驗證 |
| 稽核結果轉交研究 | `AuditRecord`／`AuditList`／`AuditOnly` 被研究入口拒絕 | 拒絕 | `test_audit_list_cannot_be_handed_to_research`、`test_audit_record_cannot_be_handed_to_a_research_entry` | 已封鎖（載體內） |
| 稽核服務回傳原始資料 | `assert_summary` | DataFrame、ORM、Row、Result、Session、查詢句柄皆 `TypeError` | `test_audit_service_returns_summaries_only`、`test_audit_service_cannot_return_rows_sessions_or_query_handles` | 已封鎖 |
| API 明細 | 預設 403；`purpose=display` 持 `DISPLAY` | 帶 `pit_warning`、`X-PIT-Not-For-Research` | `test_api_institutional_refuses_by_default_and_labels_display` | 已接，行為改變 |
| API 覆蓋 | `OPERATIONS_METADATA` | 只回日期範圍與筆數 | `test_api_coverage_exposes_only_range_and_count` | 已接 |
| 誰能持有 capability | 固定名單 | 新增即測試失敗 | `test_only_the_controlled_services_open_restricted_datasets` | 已接 |
| 純技術回測 | — | 正常 | `test_pure_technical_backtest_still_runs` | 正常 |

## 殘餘信任邊界
見 `ROOT_CAUSE_AND_REPRODUCIBILITY.md` 第 9 節：研究外的原生 SQL、未標記的研究入口、DBAPI 游標與資料庫存取、`AuditRecord` 被轉成普通 dict 後的記憶體複製、API 行程外的使用者、鎖定檔沒有套件雜湊。真正的封鎖需要資料庫層（研究用角色沒有這三張表的權限），要 migration／帳號變更，**未授權、未做**。
