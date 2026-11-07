# 受控資料邊界與威脅模型

**狀態：PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護；研究 CLI 在未設定研究登入時僅有應用層（C3 未成立）。**

**第七輪重申：C3 與資料庫端強制仍未成立；同程序不受信任策略仍不受保護；研究 CLI 在未設定 `AQT_RESEARCH_DATABASE_URL` 時只有應用層。** 以 `aqt_research` 身分在拋棄式 PostgreSQL 裡的權限驗證（`isolation/privilege_check_output.txt`）只證明提案可行。

**本輪（第六輪）明寫：C3（資料庫角色）與資料庫端強制目前仍未成立；同程序不受信任策略仍不受保護。** 本輪修的是應用層的時間截止，以及未套用的資料庫端提案的語意——它們不代表資料庫已強制任何事。

本輪（第五輪）：資料庫角色提案已改為對五張受限／衍生表完全 fail closed（`backend/ops/research_role.sql`，不再對 `raw_payloads`、`data_quality_issues` 授與 SELECT），並提出未套用的資料庫端窄介面（`DB_SIDE_INTERFACE_PROPOSAL.md`、`backend/alembic/proposed/0005c_research_api.py`）。三個指令入口（`factor-study`、`research-registry`、`reconcile-job`）有了直接入口測試。**C3 僅在角色與資料庫端窄介面真正套用後才成立，現在不成立。**

本輪（commit 見 `INDEPENDENT_REVIEW_REQUEST.md`）針對獨立審查的三項發現，並在新的暫時整合（`INTEGRATION_PIT2.md`：PR #7 → #9 → PIT → #8，PIT 360 passed、整合 436 passed）上重新驗證：
1. `raw_payloads` 已移出研究允許清單，改為窄介面（見下「raw_payloads 與 data_quality_issues：窄介面」）——已實作，待再審。
2. `data_quality_issues` 已移出研究允許清單，改為帶來源與時間規則的 view——已實作，待再審；**沒有 schema 層的來源欄位**（提案，未套用），目前靠 `dataset` 白名單 fail closed。
3. 同程序策略信任邊界：**硬限制，沒有實作隔離**；只加測試與文件，並提出最小獨立 runner 設計（下，未實作）。

在審查者確認前，不使用「已防護」一詞。未整合至 PR #7／#8／#9 前不可宣稱正式防護。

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

## raw_payloads 與 data_quality_issues：窄介面
審查指出：先前 `raw_payloads` 在通用允許清單內，但它可能含法人／融資券／估值的原始回應；`data_quality_issues` 也在清單內，卻可能由受限資料導出。兩者都已移出 `RESEARCH_READ_TABLES`，研究直接 `select` 任何一張都被 `ResearchSession` 拒絕（`not on the research allowlist`），不論是 `select`、聚合、子查詢、CTE、union、join、`get`、寫入。

**raw_payloads**——只有 `ResearchSession.observed_payloads(dataset, since=, as_of=, decision_at=)`：
- 資料集只限 `twse_institutional`、`tpex_institutional`，並且 `source` 必須是對應的 `twse`／`tpex`；其他名稱（含大小寫變形、空字串、`raw_payloads`）拒絕。
- `fetched_at <= decision_at`、`http_status=200`、`parse_status='OK'` 與每日取最新版，都在方法**內部**套用，呼叫端不能省略；`decision_at` 缺或無時區拒絕。
- `raw_payload_marker()` 只回傳最大 id（資料版本標記，一個數字），不回傳內容。
- `ResearchSession` 的公開方法集合被測試固定：新增一個方法就是新增一道門，必須同時修改測試並審查。

**data_quality_issues**——只有 `quality_view(known_at)`，一個把規則包在裡面的子查詢：
- 來源規則：`dataset` 必須在 `RESEARCH_QUALITY_DATASETS`（`daily_prices`、`corporate_actions`、`trading_restrictions`、`market_indices`）。`institutional_trades`、`margin_trades`、`valuations`（受限資料導出的旗標）與**任何未宣告的值**一律不可見——fail closed。
- 時間規則：給了決策時間，就要 `known_at <= 決策時間` 且 `effective_at <= 決策時間`。修訂後才知道的旗標不會影響較早的回測、因子、選股。
- `universe`（`ERROR` 排除）、`tradability`（`blocks_backtest`）與 `fingerprint`（資料版本）都改讀這個 view；指紋因此不再包含受限導出的旗標，也不會因它們改變。
- 只有 `quality_view()` 建出的物件被辨識為已審查（內部標記）；手工建一個同名子查詢仍被拒絕。
- **禁止表集合優先於允許清單**：`RESEARCH_FORBIDDEN_TABLES`（受限三表、`raw_payloads`、`data_quality_issues`）在 `ResearchSession._check` 裡先於 `RESEARCH_READ_TABLES` 檢查。日後有人單純把名稱加回允許清單，仍然被拒絕；測試同時斷言兩個集合不相交，且禁止檢查在原始碼中先於允許清單檢查。
- 限制：資料表沒有「由哪個版本的受限資料導出」的欄位，所以是整類排除，不是逐筆判斷。補上來源與版本欄位需要 migration（提案，未套用、不在 alembic 版本鏈）。品質檢查 `check_institutional` 的旗標因此不能給研究使用；它仍可供稽核服務。

直接測試（`tests/test_pit_provenance.py`，全部通過）：
- raw_payloads 直接讀取：`test_raw_payloads_cannot_be_selected_directly_by_research`（10 種寫法）、`test_raw_payloads_get_and_write_and_guarded_entries_are_refused_too`
- 窄介面：`test_observed_payloads_returns_only_what_had_been_fetched_by_the_cutoff`、`test_observed_payloads_refuses_every_other_dataset`（7 種名稱）、`test_observed_payloads_needs_an_aware_cutoff`、`test_raw_payload_marker_is_only_a_number`、`test_the_narrow_interface_is_exactly_this_list__a_new_door_needs_a_review`
- quality：`test_quality_issues_cannot_be_selected_directly_by_research`、`test_quality_issues_about_restricted_datasets_are_invisible_to_research`、`test_a_declared_dataset_issue_still_works`、`test_a_flag_known_only_after_the_decision_does_not_touch_the_earlier_decision`、`test_the_data_version_ignores_restricted_derived_issues_and_sees_declared_ones`
- 禁止表優先（結構性防回歸）：`test_the_forbidden_set_wins_over_the_allowlist`、`test_forbidden_and_allowed_sets_are_disjoint_and_cover_the_known_holes`、`test_the_forbidden_check_runs_before_the_allowlist_check_in_the_source`
- observed-data 逐向量：`test_the_2215_revision_never_reaches_a_1745_decision`（來源、端點、版本時間、cutoff、內容雜湊；22:15 的修訂值 `999,999` 不在 17:45 決策拿到的內容裡）、`test_institutional_as_observed_gives_the_1745_value_at_1745_and_the_revision_after_2215`、`test_a_stored_response_that_does_not_match_its_hash_fails_closed`
- 變異檢查（提交前做過，各被至少一個測試抓到）：A 把兩張表加回允許清單並拿掉禁止檢查；B 拿掉 `observed_payloads` 的 `fetched_at` 截止；C 拿掉 quality view 的 `dataset` 規則
- 信任邊界：`test_untrusted_strategy_code_in_the_same_process_is_a_hard_limit__not_a_protected_case`

## 時間截止是必填（第六輪）
- `ResearchSession.raw_payload_marker(decision_at, since, as_of)`（第七輪起三個都必填，見下一節）：`decision_at` 必填且需時區；只計入與 `observed_payloads` 相同的兩個法人資料集與來源、`fetched_at <= decision_at`、HTTP 200、解析成功的 payload。以前是全表最大 id：較晚取得或修訂的 payload 會改變較早決策日的資料版本。
- `quality_view(known_at)`：**沒有預設值**；缺值、naive 或非 datetime 一律 `DatasetNotAllowed`；永遠套用 `known_at <= cutoff` 與 `effective_at <= cutoff`。研究呼叫點：`universe`（`known_at`）、`tradability`（`known_at`）、`fingerprint`（預設為視窗結束日的決策時間 18:00）、`records.data_version`（同上）；測試用 spy 與 AST 掃描固定「每個呼叫點都帶 cutoff」。
- **語意變更：** 資料指紋與資料版本現在在視窗最後一個決策時間截止。視窗結束之後才知道的旗標或 payload 不會改變該視窗的指紋（以前旗標會）；受影響的已存回測由 `run_validity` 標記 `NEEDS_RERUN`。`tests/test_backtest.py` 有一個斷言因此改了。
- 資料庫端提案（未套用）的函式同樣缺 cutoff 就 `RAISE`；naive 與 aware 在資料庫層分不出來，由應用層拒絕。
- 回歸測試：`tests/test_pit_cutoffs.py`（22 項）。**提案函式的測試只固定語意，不代表資料庫已強制。**

## marker 的資料日期範圍與研究登入模式（第七輪）
**1. marker 與 `observed_payloads` 同一份契約。** `raw_payload_marker(decision_at, since, as_of)` 以前只有 `decision_at`：窗口外（未來日期、很早以前）但白名單內且在 cutoff 前取得的 payload 仍會改變最大 id，所以它不能代表「該回測窗口可讀的原始資料」。現在：只計入兩個資料集／來源、`data_date > since AND data_date <= as_of`、`fetched_at <= decision_at`、200、解析成功。`require_range`：`since`、`as_of` 必須是 `date`（不是 `datetime`、字串、整數、`None`），且 `since < as_of`；缺漏、反轉、空範圍、型別錯誤一律 `DatasetNotAllowed`。`observed_payloads` 也用同一個檢查。
- 呼叫點：`records.data_version` 傳入 `fingerprint_window(start, end)`（`since = start − 400 天 − 1 天`、`as_of = end`，也就是指紋真正讀的範圍，含 lookback）與 `at_tpe(end, 18:00)`；`observed.institutional_as_observed` 本來就傳 `since`／`as_of`。AST 測試固定所有呼叫都帶參數。
- 提案 `0005c`：`raw_payload_marker(p_since, p_as_of, p_decision_at)`，`observed_payloads` 也檢查 `since`／`as_of`；缺值或 `since >= as_of` → `RAISE`。
- 回歸測試 `tests/test_pit_window.py`：窗口外（未來日期、恰好等於 since、很早以前，各種來源）的合法 payload 不改變 marker、`data_version` 摘要、manifest、指紋；窗口內的才會；缺漏／反轉／空／型別錯誤的範圍（11 種）對 marker 與 `observed_payloads` 都 fail closed；提案函式在拋棄式測試庫與應用層逐窗口比對（只代表語意）。

**2. 沒有研究登入時的行為（C3 一律標示未成立）。** 預設（開發）：回退到應用程式登入，`research_protection()` 回報 `mode=application_layer_only, c3_established=false`；日誌、stderr（`RESEARCH PROTECTION: application_layer_only; C3 (database role) NOT established; …`）、指令的 JSON 輸出（`protection`）都標示。**即使設定了研究登入也標示 `c3_established=false`**：本程序無法驗證該登入能讀什麼，角色與資料庫端介面都只是提案。`AQT_RESEARCH_REQUIRE_LOGIN=true`（production-safe 模式）：缺 `AQT_RESEARCH_DATABASE_URL` 時研究指令直接拒絕執行（`SystemExit`），不回退。預設仍是開發回退，所以預設下的研究只受應用層保護。測試：`tests/test_research_login_modes.py`；整合專屬 CLI 測試涵蓋 `factor-study`、`research-registry`。`.env.example` 記載同樣內容。沒有改動任何正式環境設定。

## 同程序策略的信任邊界（硬限制）與最小獨立 runner 設計
**硬限制：不受信任的策略程式碼不可在持有 Session 的同一程序內執行。** `ResearchSession._session` 是普通的私有屬性；從它可以拿到連線、bind 與所有資料表，`gc`、`ctypes`、環境變數也都碰得到。研究入口的 `research_guard` 只是 contextvar，不是邊界。能被支持的情況只有「本倉庫內經過審查的策略程式」。外來策略、外掛、機器產生未審的程式碼，在做到下面的設計之前，不得執行，文件也不得說這個邊界能保護它們。

最小設計（**只是設計，沒有實作程序隔離**）：
1. 兩個程序：**資料伺服器**（受信任，持有 Session 與憑證）與 **runner**（執行策略，不持有任何應用程式憑證）。runner 的環境變數為空，執行在沒有資料庫網路路徑的容器（獨立 compose 網路）、唯讀檔案系統、無網路。
2. 兩者之間只有一條通道（pipe 或 Unix socket），只傳固定的 RPC：`DataView` 的公開方法（價格、指標、universe、`institutional_observed` 等）。runner 拿到的 `view` 是代理物件，沒有 `_s`；回傳值是純資料（DataFrame 序列化）。
3. 回測引擎留在資料伺服器；每個決策日把「截至決策時間的 `view`」交給 runner 執行 `target_weights`，只取回權重。
4. 資料庫端另有 `aqt_research` 角色（對五張表沒有任何權限）作第二道，因為伺服器程序本身也只需要研究表；它讀 `raw_payloads`／品質旗標的子集只能經 `research_api` 函式。
5. 驗收測試：runner 內 `os.environ` 沒有任何連線字串；嘗試連資料庫逾時／拒絕；RPC 方法清單被測試固定；試圖呼叫清單外的方法被伺服器拒絕。
代價：每個決策日的序列化與程序往返；`Strategy` 介面不變，所以現有策略可移植。這一輪不實作。

## 仍未解決的威脅模型
1. **同一程序的惡意程式碼**（威脅 2）：不隔離；上述為硬限制。
2. **研究外的原生 SQL 不分類**：研究入口外、沒有 capability 的 `text("select * from margin_trades")` 目前不會被擋（有測試記錄）。補償是研究內拒絕所有原生 SQL，以及固定能提到這三張表與持有 capability 的模組。
3. **原生 DBAPI 游標、`psql`、有資料庫權限的人**不經過任何 SQLAlchemy 事件。
4. **研究與應用程式同程序、同環境變數**：真正的憑證移除需要程序分離或資料庫角色，未授權、未做。
5. **資料庫端窄介面只有提案**：角色現在對五張表完全沒有權限，但這讓應用層窄介面（透過呼叫者的連線讀 `raw_payloads`、`data_quality_issues`）在該角色下無法運作；套用角色之前必須先有 `research_api` 函式並改應用程式呼叫它。兩者都未套用，所以這兩張表目前只受應用層保護。
5b. **`data_quality_issues` 沒有來源欄位**：先前研究會讀到由受限資料導出的旗標；現在整類排除（`dataset` 白名單），但要逐筆判斷（保留合法旗標）需要 schema 欄位，提案未套用。另：稽核服務仍會寫入這張表，研究只經 view 讀。
6. **API**：`/api/stocks/{code}/institutional?purpose=display` 仍回傳原始值（有 `X-PIT-Not-For-Research` 標頭與 `pit_warning`），程序外的使用者無法控制。
7. **鎖定檔的雜湊只涵蓋 linux/amd64**；基底映像 digest 若被移除則無法重建。
8. **五組一致不是證明沒有其他非決定性。**
9. **修正未整合到 PR #7、#8、#9，正式環境沒有部署，所以不可宣稱正式防護。** 整合補丁含手動衝突處理，真正合併時要逐一確認。
