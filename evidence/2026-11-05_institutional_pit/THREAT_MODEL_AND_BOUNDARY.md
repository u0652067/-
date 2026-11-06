# 受控資料邊界與威脅模型

**狀態：PIT 防護部分完成：正常研究路徑已無繞過入口，待獨立審查（對同一程序中惡意程式碼無法隔離；未整合至 PR #7／#8／#9 前不可宣稱正式防護）。**

## 兩種威脅，要分開看
| | 威脅 | 這個設計的立場 |
|---|---|---|
| **1** | **正常程式碼誤用**：研究、策略、因子、選股程式不小心（或寫法改了）用到不該用的資料、連線或稽核結果 | **防止**。每一條都有直接測試，見下 |
| **2** | **同一個 Python 程序裡有意繞過的程式碼**：讀私有屬性、`gc`、`ctypes`、動態匯入、改別的模組 | **無法完全隔離**。Python 做不到。我們做三件事：用語法測試禁止常見手法（`importlib`、`__import__`、`eval`、`exec`、`gc`、`ctypes`、`environ`…）、用匯入圖固定哪些模組碰得到什麼、並把真正的隔離交給程序外的機制（資料庫角色，見最後一節）。`test_same_process_code_that_goes_out_of_its_way_is_not_isolated__documented_limit` 把這個缺口記錄成測試 |

**所以這份防護只能說「正常研究路徑沒有繞過入口」，不能說「研究資料絕對隔離」。**

## 受控資料邊界圖
```
 啟動端（唯一擁有引擎與設定的地方）            ← aqt.cli、aqt.research.dry_run、aqt.research.research_run
   │  只交出 Session，不交出連線字串
   ▼
 研究入口 @guarded                              ← run_backtest、out_of_sample、walk_forward、run_study、build_universe…
   │  ① 引數裡有 AuditRecord／AuditList／AuditOnly → 拒絕（含巢狀）
   │  ② 引數裡的 Session → 換成 ResearchSession(purpose=RESEARCH)；DataView、Backtester 建構時也換
   ▼
 ResearchSession（受控的 repository，研究邏輯唯一拿得到的資料把手）
   │  只有 execute／scalars／scalar／get／add／add_all／flush；沒有 connection、bind、get_bind、begin、commit、query、exec_driver_sql
   │  每個陳述先看資料表物件（不看 SQL 文字）：
   │     原生 SQL、DDL、無法分類        → 拒絕（fail closed）
   │     受限資料集（法人、融資券、估值）→ 拒絕
   │     不在研究允許清單的資料表        → 拒絕（未知資料集 fail closed）
   │     寫入：只准研究自己的紀錄表      → 其餘拒絕
   │     參數或物件帶有稽核結果          → 拒絕
   ▼
 真正的 Session → Engine 的 before_execute／before_cursor_execute（第二層：研究內仍拒絕原生 SQL 與受限資料集）
   ▼
 PostgreSQL（應用程式的登入；或 AQT_RESEARCH_DATABASE_URL 的研究登入——提案角色 backend/ops/research_role.sql，未套用）
```

## 被移除或封裝的入口
| 入口 | 處理 | 直接證據 |
|---|---|---|
| `Session` 把手 | 研究邏輯只拿 `ResearchSession`；`@guarded`、`DataView`、`Backtester` 一律換掉 | `test_the_real_session_never_enters_research_code` |
| 連線、`bind`、`get_bind`、`begin`、`commit`、`query`、`exec_driver_sql`、`raw_connection` | 沒有這些屬性 | `test_a_strategy_finds_no_connection_raw_sql_or_unknown_dataset`（策略在回測裡逐一嘗試） |
| 原生 SQL | `ResearchSession` 拒絕；連線層在研究內也拒絕；`fingerprint.py`、`observed.py` 改為 SQLAlchemy 建構 | 11 種原生寫法測試；指紋與舊版逐字相同 |
| 未知資料集 | 不在 `RESEARCH_READ_TABLES` 就拒絕 | `test_an_undeclared_dataset_fails_closed_like_a_restricted_one` |
| 未附用途的讀取 | `ResearchSession` 必須有 `purpose`；假的用途或外來把手拒絕 | `test_a_read_without_a_purpose_or_with_a_foreign_handle_fails_closed` |
| 資料庫與設定的匯入 | 研究邏輯的匯入圖碰不到 `aqt.db`、`aqt.config`；只有 runner 擁有引擎與設定；`universe` 的門檻改為程式常數 | `test_research_cannot_import_the_database_the_configuration_ingestion_or_an_audit_module`、`test_only_the_runners_own_the_engine_and_the_settings` |
| ingest／repository／pipeline | 匯入圖碰不到；`observed.py` 改用純解析器 | 同上 |
| 環境變數、動態匯入、驅動程式 | 語法測試禁止 `environ`、`getenv`、`importlib`、`__import__`、`eval`、`exec`、`psycopg`、`create_engine`、`ctypes`、`gc`… | `test_research_modules_contain_no_driver_engine_environment_or_raw_sql_syntax` |
| 稽核模組 | 匯入圖碰不到任何定義 `@audit_only` 的模組 | 同上 |
| API | API 的匯入圖碰不到研究；研究碰不到 API | `test_the_api_does_not_reach_research_and_research_does_not_reach_the_api` |
| 掃描器 | 沒有這種程式；出現時有測試強制它接上守門 | `test_no_scanner_exists_yet_outside_the_guard` |
| 憑證 | 研究命令用 `research_engine()`：設了 `AQT_RESEARCH_DATABASE_URL` 就用另一個登入，否則警告「只有應用層防護」 | `test_research_commands_use_the_research_login_when_one_is_configured`、`test_without_a_research_login_the_fallback_is_loud` |

**這裡沒有做的：** 研究執行仍和應用程式在同一個程序，程序環境裡仍有 `AQT_DATABASE_URL`。把研究放到另一個沒有憑證的程序，或給它沒有三張表權限的資料庫登入，才是真正的移除；後者的 SQL 是 `backend/ops/research_role.sql`（**只是提案，沒有套用，要有資料庫管理權限的人執行**）。

## 繞過測試
**連線層（SQLAlchemy 資料表物件辨識）：**
- `test_other_raw_fragments_inside_research_fail_closed`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says`
- `test_raw_sql_outside_research_is_not_classified__the_documented_residual_gap`
- `test_reflected_table_is_found`
- `test_restricted_dataset_is_found_however_the_statement_is_written`
- `test_the_guard_does_not_read_sql_text_at_all`

**受控資料存取層與匯入邊界（`tests/test_research_boundary.py`，19 種）：**
- `test_a_read_without_a_purpose_or_with_a_foreign_handle_fails_closed`
- `test_a_strategy_finds_no_connection_raw_sql_or_unknown_dataset`
- `test_an_undeclared_dataset_fails_closed_like_a_restricted_one`
- `test_audit_results_are_not_copyable_inside_research`
- `test_audit_results_cannot_be_persisted_by_research`
- `test_no_research_command_builds_its_own_connection`
- `test_only_the_runners_own_the_engine_and_the_settings`
- `test_real_audit_services_feed_nothing_into_research`
- `test_research_cannot_import_the_database_the_configuration_ingestion_or_an_audit_module`
- `test_research_commands_use_the_research_login_when_one_is_configured`
- `test_research_modules_contain_no_driver_engine_environment_or_raw_sql_syntax`
- `test_research_writes_only_its_own_records`
- `test_same_process_code_that_goes_out_of_its_way_is_not_isolated__documented_limit`
- `test_the_api_does_not_reach_research_and_research_does_not_reach_the_api`
- `test_the_proposed_research_role_never_grants_the_restricted_tables`
- `test_the_real_session_never_enters_research_code`
- `test_the_research_allowlist_holds_no_restricted_table_and_no_ingest_or_audit_data`
- `test_universe_thresholds_do_not_come_from_the_environment`
- `test_without_a_research_login_the_fallback_is_loud`

## AuditOnly 的服務／模組邊界
1. 稽核只經 `@audit_only` 服務（`quality.check_institutional`、`integrity.run_integrity_check`；整合中另有 `reconcile`、`table_audit`）。
2. 服務在研究入口內**拒絕執行**，即使沒有任何查詢。
3. 服務**只能回傳摘要**：數字、字串、日期、旗標、雜湊與它們組成的容器。DataFrame、陣列、ORM 物件、Row、Result、Session、Connection、可呼叫物件（可重用的查詢句柄）、產生器都 `TypeError`（`test_audit_service_returns_summaries_only`、`test_audit_service_cannot_return_rows_sessions_or_query_handles`）。
4. 結果標記為 `AuditRecord`／`AuditList`。**API 型別**：研究入口、`ResearchSession.execute` 的參數、`ResearchSession.add` 的物件，收到它們一律拒絕（含巢狀）。**序列化**：研究內 `copy`、`deepcopy`、`pickle` 它們也拒絕（`test_audit_results_are_not_copyable_inside_research`）；`json.dumps` 仍可用，因為內容只是摘要，CLI 報告需要。**整合**：`test_real_audit_services_feed_nothing_into_research` 用真正的稽核服務輸出去試三個研究出口。
5. **模組邊界**：稽核模組不在研究的匯入圖內；哪些模組可以持有哪個 capability 由 `test_only_the_controlled_services_open_restricted_datasets` 固定。
6. **無法在同一程序防止的：** `dict(record)` 之後的普通 dict，在不屬於研究入口的程式碼裡可以被傳遞。所以不做「絕對隔離」的宣稱，限制收斂在：服務只回摘要、研究內拒絕稽核服務與載體、匯入圖不連通。

## 稽核測試
- `test_audit_function_is_refused_inside_research_even_without_sql`
- `test_audit_list_cannot_be_handed_to_research`
- `test_audit_only_cannot_be_used_inside_research`
- `test_audit_only_entries_work_through_the_context`
- `test_audit_only_may_read_for_verification`
- `test_audit_only_verifies_raw_data_and_ledger`
- `test_audit_read_is_logged_with_the_risk`
- `test_audit_record_cannot_be_handed_to_a_research_entry`
- `test_audit_record_inside_strategy_params_is_refused`
- `test_audit_result_cannot_be_opened_in_research`
- `test_audit_result_cannot_be_passed_to_a_research_entry`
- `test_audit_result_cannot_be_read_around_the_wrapper`
- `test_audit_results_are_not_copyable_inside_research`
- `test_audit_results_cannot_be_persisted_by_research`
- `test_audit_service_cannot_return_rows_sessions_or_query_handles`
- `test_audit_service_returns_summaries_only`
- `test_factor_context_cannot_reach_audit_data`
- `test_integrity_check_is_an_audit_service`
- `test_ledger_alone_never_makes_a_date_usable`
- `test_ledger_is_hash_chained_and_detects_edits_removal_and_reordering`
- `test_ledger_rejects_a_deleted_entry`
- `test_ledger_rejects_a_duplicate_entry_id`
- `test_ledger_rejects_a_modified_middle_entry`
- `test_ledger_rejects_a_wrong_previous_hash`
- `test_ledger_rejects_an_illegal_outcome_and_a_legacy_entry_after_the_first_line`
- `test_ledger_rejects_an_illegal_status`
- `test_quality_check_is_an_audit_service`
- `test_real_audit_services_feed_nothing_into_research`
- `test_reconcile_audit_entry_is_allowed_and_refused_in_research`
- `test_research_cannot_import_the_database_the_configuration_ingestion_or_an_audit_module`
- `test_research_code_does_not_import_audit_modules`
- `test_research_entry_given_an_audit_result_is_refused`
- `test_rollback_is_allowed_only_before_any_audit_record`
- `test_selection_context_cannot_reach_audit_data`
- `test_strategy_context_cannot_reach_audit_data`
- `test_table_audit_compares_old_columns_after_a_migration_added_some`
- `test_table_audit_covers_every_table_and_detects_one_changed_value`
- `test_table_audit_entry_is_allowed_and_refused_in_research`
- `test_the_research_allowlist_holds_no_restricted_table_and_no_ingest_or_audit_data`

## 仍未解決的威脅模型
1. **同一程序的惡意程式碼**（威脅 2）：不隔離。
2. **研究外的原生 SQL 不分類**：研究入口外、沒有 capability 的 `text("select * from margin_trades")` 目前不會被擋（有測試記錄）。補償是研究內拒絕所有原生 SQL，以及固定能提到這三張表與持有 capability 的模組。
3. **原生 DBAPI 游標、`psql`、有資料庫權限的人**不經過任何 SQLAlchemy 事件。
4. **研究與應用程式同程序、同環境變數**：真正的憑證移除需要程序分離或資料庫角色，未授權、未做。
5. **稽核結果寫入 `data_quality_issues`**，研究會讀到由受限資料導出的旗標（不是原始值）。
6. **API**：`/api/stocks/{code}/institutional?purpose=display` 仍回傳原始值（有 `X-PIT-Not-For-Research` 標頭與 `pit_warning`），程序外的使用者無法控制。
7. **鎖定檔的雜湊只涵蓋 linux/amd64**；基底映像 digest 若被移除則無法重建。
8. **五組一致不是證明沒有其他非決定性。**
9. **修正未整合到 PR #7、#8、#9，正式環境沒有部署，所以不可宣稱正式防護。** 整合補丁含手動衝突處理，真正合併時要逐一確認。
