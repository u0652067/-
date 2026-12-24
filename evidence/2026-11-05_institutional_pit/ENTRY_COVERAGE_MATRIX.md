# 入口覆蓋矩陣

Guard 檔案：`backend/aqt/capability.py`（單一來源）。兩層：**ResearchSession**（研究唯一的資料把手，每個陳述先看資料表物件）與連線層 `before_execute`／`before_cursor_execute`。不比對 SQL 文字。邊界圖、威脅模型、繞過測試見 `THREAT_MODEL_AND_BOUNDARY.md`。

| 入口 | 研究拿到的把手 | 受限資料表 | 未知資料表 | 原生 SQL | 直接測試 | 狀態 |
|---|---|---|---|---|---|---|
| 回測 `run_backtest`／`Backtester` | `ResearchSession`（`@guarded`、建構時換） | 拒絕 | 拒絕 | 拒絕 | `test_backtest_entry_refuses`、`test_a_strategy_finds_no_connection_raw_sql_or_unknown_dataset` | 已封鎖 |
| 樣本外、Walk-forward、`run_and_save` | 同上 | 拒絕 | 拒絕 | 拒絕 | `test_evaluation_entries_refuse`、`test_every_entry_point_is_guarded` | 已封鎖 |
| 策略 `target_weights(view, …)` | 只拿 `DataView`；`view._s` 是 `ResearchSession` | 拒絕 | 拒絕 | 拒絕 | `_Probe` 策略逐一嘗試連線屬性與查詢 | 已封鎖 |
| 因子研究（PR #8） | `@guarded`（整合補丁）→ `ResearchSession` | 拒絕 | 拒絕 | 拒絕 | `test_factor_study_entry_refuses`（整合） | 只在整合驗證 |
| 選股 `build_universe` | `@guarded` | 拒絕 | 拒絕 | 拒絕 | `test_selection_entry_refuses` | 已封鎖 |
| `DataView` | 建構時換成 `ResearchSession` | 拒絕 | 拒絕 | 拒絕 | `test_dataview_refuses_direct_and_indirect_reads`、`test_the_real_session_never_enters_research_code` | 已封鎖 |
| 掃描器 | — | — | — | — | `test_no_scanner_exists_yet_outside_the_guard` | 不存在 |
| 研究程式取得資料庫／設定／憑證 | 匯入圖不連通；只有 runner 擁有引擎 | — | — | — | `test_research_cannot_import_the_database_the_configuration_ingestion_or_an_audit_module`、`test_only_the_runners_own_the_engine_and_the_settings` | 已封鎖 |
| 研究程式用驅動程式、環境變數、動態匯入 | 語法測試禁止 | — | — | — | `test_research_modules_contain_no_driver_engine_environment_or_raw_sql_syntax` | 已封鎖 |
| API 研究路徑 | API 與研究的匯入圖互不相通 | — | — | — | `test_the_api_does_not_reach_research_and_research_does_not_reach_the_api` | 已封鎖 |
| 稽核服務（quality、integrity；整合：reconcile、table_audit） | `@audit_only`：研究內拒絕、只回摘要 | 研究外允許 | — | 研究外不分類 | `test_quality_check_is_an_audit_service`、`test_audit_service_returns_summaries_only` | 受控服務 |
| 稽核結果進研究 | `AuditRecord`／`AuditList`／`AuditOnly` 被拒絕；不可複製、序列化 | 拒絕 | — | — | `test_real_audit_services_feed_nothing_into_research`、`test_audit_results_are_not_copyable_inside_research`、`test_audit_results_cannot_be_persisted_by_research` | 已封鎖（載體內） |
| Repository 寫入（ingest） | 連線層：需 `INGEST` | 直接呼叫拒絕 | — | — | `test_repository_direct_write_refuses` | 已封鎖 |
| API 明細／覆蓋 | `DISPLAY`、`OPERATIONS_METADATA` | 預設 403／只回範圍與筆數 | — | — | `test_api_institutional_refuses_by_default_and_labels_display` | 已接 |
| 研究憑證 | `research_engine()`；提案角色 `backend/ops/research_role.sql` | 角色無三表權限 | — | — | `test_research_commands_use_the_research_login_when_one_is_configured`、`test_the_proposed_research_role_never_grants_the_restricted_tables` | 提案，**未套用** |
| 研究讀 `raw_payloads` | 不在允許清單；唯一的門是 `ResearchSession.observed_payloads`（兩個法人資料集、來源比對、`fetched_at` 截止在方法內）與 `raw_payload_marker(decision_at)`（一個數字；必填 cutoff，只計入同一白名單與 `fetched_at <= decision_at` 的 payload） | 直接 select 拒絕 | 拒絕 | 拒絕 | `tests/test_pit_provenance.py`：`test_raw_payloads_cannot_be_selected_directly_by_research`（10 種）、`test_observed_payloads_*` | 已封鎖（窄介面；`RESEARCH_FORBIDDEN_TABLES` 優先於允許清單） |
| 研究讀 `data_quality_issues` | 不在允許清單；唯一的門是 `quality_view(known_at)`（**必填、無預設值**）：`dataset` 白名單＋`known_at`／`effective_at` 截止在 view 內；`universe`、`tradability`、`fingerprint` 都改讀它 | 受限資料導出的旗標不可見 | 未宣告的 `dataset` 不可見 | 拒絕 | `test_quality_issues_*`、`test_a_flag_known_only_after_the_decision_does_not_touch_the_earlier_decision` | 已封鎖（整類排除；無來源欄位） |
| 指令列入口（`aqt.cli`） | 每個指令必須分類為 research／audit／other；research 指令只用 `research_engine()`；PR #8／#9 的 `factor-study`、`research-registry`、`reconcile-job` 在其模組不存在時被固定為不存在 | 依各入口 | 依各入口 | 依各入口 | PIT：`tests/test_cli_entry_rules.py`；整合：`tests/test_integration_cli_entries.py`（7 項，直接驅動 `cli.main`） | 已測（整合）；PIT 分支固定為不存在 |
| 研究指令的登入模式 | 預設：回退到應用程式登入，一律標示「僅應用層、C3 未成立」（日誌、stderr、JSON）；`AQT_RESEARCH_REQUIRE_LOGIN=true`：缺研究登入就拒絕執行 | — | — | — | `tests/test_research_login_modes.py`；整合：`tests/test_integration_cli_entries.py` | 已測；預設下只有應用層 |
| 研究登入的資料庫權限 | `ops/research_role.sql` 對五張表（受限三表、`raw_payloads`、`data_quality_issues`）完全沒有權限；DB 端窄介面只有提案 | 角色層拒絕（**未套用**） | 角色層拒絕（未套用） | 角色層拒絕（未套用） | `tests/test_research_role_sql.py`（靜態，12 項） | 提案，**未套用；套用會讓現有研究命令停擺** |
| **研究外的原生 SQL** | **不分類** | **不拒絕** | — | **不拒絕** | `test_raw_sql_outside_research_is_not_classified__the_documented_residual_gap` | **殘餘缺口** |
| **同一程序中有意繞過的程式碼**（`ResearchSession._session`） | 無法隔離；**硬限制：不受信任的策略不可在同一程序執行**；最小獨立 runner 設計見 `THREAT_MODEL_AND_BOUNDARY.md`（未實作） | — | — | — | `test_same_process_code_that_goes_out_of_its_way_is_not_isolated__documented_limit`、`test_untrusted_strategy_code_in_the_same_process_is_a_hard_limit__not_a_protected_case` | **殘餘缺口（硬限制）** |
