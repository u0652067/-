# 測試集合差異

| 分支／commit | 測試數 | 組成 |
|---|---:|---|
| main | 138 | 基準 |
| PR #7 | 153 | main + 15 |
| PR #8 | 154 | main + 16 |
| PR #9 | 180 | PR #7 + 27 |
| PIT 本版 | 303 | main + 165（舊版 guard 的 225 加上繞過、稽核邊界、指紋等價、鎖定測試） |
| 全部暫時整合 | 379 | PIT + PR #7 15 + PR #8 16 + PR #9 27 + 整合測試 |

PIT 分支基於 main，不含 PR #7、#8、#9 的測試，所以不是 170 或 180。

## 確認沒有假綠
- main 的 138 項全部在 PIT 分支，0 項遺漏。
- 225 PASSED，0 skipped，0 xfail。
- 先前的通過依賴當次雜湊種子。整合版用未設定、種子 0、1、15、39 各跑一次獨立程序，都是 301 passed，測試名單相同（見 `ROOT_CAUSE_AND_REPRODUCIBILITY.md`）。
- 既有測試修改（見 `ROOT_CAUSE_AND_REPRODUCIBILITY.md`）2 處：`conftest.py` 新增 `TEST_HARNESS`（只存在測試行程），讓舊測試可檢查這些表；`test_api_scheduler.py` 的 API 網址加 `purpose=display`。`test_observed_pit.py` 不使用 harness，和正式環境一樣預設拒絕。

## 整合失敗
見 `INTEGRATION_FAILURES.md`。

## 新增測試清單（PIT 分支，165 項）
- `test_a_capability_opens_only_its_own_tables[DISPLAY-margin_trades]`
- `test_a_capability_opens_only_its_own_tables[DISPLAY-valuations]`
- `test_a_capability_opens_only_its_own_tables[OPERATIONS_METADATA-margin_trades]`
- `test_a_capability_opens_only_its_own_tables[OPERATIONS_METADATA-valuations]`
- `test_any_query_without_a_capability_refuses[institutional_trades]`
- `test_any_query_without_a_capability_refuses[margin_trades]`
- `test_any_query_without_a_capability_refuses[valuations]`
- `test_api_coverage_exposes_only_range_and_count`
- `test_api_institutional_refuses_by_default_and_labels_display`
- `test_assert_summary_accepts_what_the_services_really_return`
- `test_audit_function_is_refused_inside_research_even_without_sql`
- `test_audit_list_cannot_be_handed_to_research`
- `test_audit_only_cannot_be_used_inside_research`
- `test_audit_only_entries_work_through_the_context`
- `test_audit_only_may_read_for_verification[institutional_trades]`
- `test_audit_only_may_read_for_verification[margin_trades]`
- `test_audit_only_may_read_for_verification[valuations]`
- `test_audit_read_is_logged_with_the_risk`
- `test_audit_record_cannot_be_handed_to_a_research_entry[in_dict]`
- `test_audit_record_cannot_be_handed_to_a_research_entry[in_list]`
- `test_audit_record_cannot_be_handed_to_a_research_entry[nested]`
- `test_audit_record_cannot_be_handed_to_a_research_entry[plain]`
- `test_audit_record_inside_strategy_params_is_refused`
- `test_audit_result_cannot_be_opened_in_research`
- `test_audit_result_cannot_be_passed_to_a_research_entry`
- `test_audit_result_cannot_be_read_around_the_wrapper`
- `test_audit_service_cannot_return_rows_sessions_or_query_handles`
- `test_audit_service_returns_summaries_only`
- `test_backtest_entry_refuses[institutional_trades]`
- `test_backtest_entry_refuses[margin_trades]`
- `test_backtest_entry_refuses[valuations]`
- `test_core_fingerprint_equals_the_raw_sql_version`
- `test_dataview_refuses_direct_and_indirect_reads[institutional_trades]`
- `test_dataview_refuses_direct_and_indirect_reads[margin_trades]`
- `test_dataview_refuses_direct_and_indirect_reads[valuations]`
- `test_dockerfile_pins_the_base_image_and_installs_with_the_lock`
- `test_evaluation_entries_refuse[out_of_sample-institutional_trades]`
- `test_evaluation_entries_refuse[out_of_sample-margin_trades]`
- `test_evaluation_entries_refuse[out_of_sample-valuations]`
- `test_evaluation_entries_refuse[walk_forward-institutional_trades]`
- `test_evaluation_entries_refuse[walk_forward-margin_trades]`
- `test_evaluation_entries_refuse[walk_forward-valuations]`
- `test_every_entry_point_is_guarded[Backtester.run]`
- `test_every_entry_point_is_guarded[DataView.fundamentals]`
- `test_every_entry_point_is_guarded[DataView.history]`
- `test_every_entry_point_is_guarded[DataView.index_close]`
- `test_every_entry_point_is_guarded[DataView.indicators]`
- `test_every_entry_point_is_guarded[DataView.institutional_observed]`
- `test_every_entry_point_is_guarded[DataView.security_types]`
- `test_every_entry_point_is_guarded[DataView.universe]`
- `test_every_entry_point_is_guarded[build_universe]`
- `test_every_entry_point_is_guarded[latest_statements_as_of]`
- `test_every_entry_point_is_guarded[main]`
- `test_every_entry_point_is_guarded[out_of_sample]`
- `test_every_entry_point_is_guarded[run_and_save]`
- `test_every_entry_point_is_guarded[walk_forward]`
- `test_every_public_dataview_read_is_guarded`
- `test_fingerprint_runs_inside_research_without_raw_sql`
- `test_gap_day_is_not_filled_from_a_neighbouring_version`
- `test_history_fetched_later_is_empty_for_past_decisions`
- `test_integrity_check_is_an_audit_service`
- `test_lockfile_matches_the_environment_the_tests_run_in`
- `test_missing_version_never_falls_back_to_current_value_or_rule_time`
- `test_naive_decision_time_is_refused`
- `test_new_security_ids_follow_code_order_whatever_the_input_order`
- `test_next_day_sees_the_revision_only_after_it_was_observed`
- `test_no_scanner_exists_yet_outside_the_guard`
- `test_only_the_controlled_services_open_restricted_datasets`
- `test_only_the_named_operational_modules_mention_the_tables`
- `test_operations_keep_working_through_their_capability`
- `test_other_raw_fragments_inside_research_fail_closed`
- `test_proposed_migration_applies_and_reverts_without_touching_the_chain`
- `test_pure_technical_backtest_still_runs`
- `test_quality_check_is_an_audit_service`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[/* margin_trades */ select 1]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[SELECT   *\n\tFROM\n   MARGIN_TRADES]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[SELECT * FROM margin_trades]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[WITH c AS (SELECT * FROM institutional_trades) SELECT * FROM c]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[select * from "margin_trades" as m]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[select * from (select * from valuations) x]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[select * from daily_prices]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[select * from margin_trades where 1=1 -- comment]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[select * from margin_trades]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[select * from public.margin_trades]`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says[select 1]`
- `test_raw_sql_outside_research_is_not_classified__the_documented_residual_gap`
- `test_reflected_table_is_found[institutional_trades]`
- `test_reflected_table_is_found[margin_trades]`
- `test_reflected_table_is_found[valuations]`
- `test_repository_direct_write_refuses[institutional]`
- `test_repository_direct_write_refuses[margin]`
- `test_repository_direct_write_refuses[valuation]`
- `test_research_code_does_not_import_audit_modules`
- `test_research_entry_given_an_audit_result_is_refused`
- `test_research_refuses_even_with_a_capability[institutional_trades]`
- `test_research_refuses_even_with_a_capability[margin_trades]`
- `test_research_refuses_even_with_a_capability[valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[core_alias-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[core_alias-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[core_alias-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[core_table-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[core_table-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[core_table-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[cte-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[cte-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[cte-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[delete-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[delete-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[delete-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[exists-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[exists-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[exists-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[join-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[join-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[join-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[lightweight_table-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[lightweight_table-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[lightweight_table-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_aliased-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_aliased-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_aliased-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_column_with_condition-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_column_with_condition-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_column_with_condition-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_count-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_count-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_count-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_select-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_select-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[orm_select-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[scalar_subquery-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[scalar_subquery-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[scalar_subquery-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[schema_qualified-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[schema_qualified-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[schema_qualified-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[subquery-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[subquery-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[subquery-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[union-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[union-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[union-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[update-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[update-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[update-valuations]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[upper_case_name-institutional_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[upper_case_name-margin_trades]`
- `test_restricted_dataset_is_found_however_the_statement_is_written[upper_case_name-valuations]`
- `test_restricted_tables_are_not_read_by_any_research_or_selection_code`
- `test_same_day_decision_sees_only_what_was_observed[t0-expected0]`
- `test_same_day_decision_sees_only_what_was_observed[t1-expected1]`
- `test_same_day_decision_sees_only_what_was_observed[t2-first]`
- `test_same_day_decision_sees_only_what_was_observed[t3-first]`
- `test_same_day_decision_sees_only_what_was_observed[t4-first]`
- `test_same_day_decision_sees_only_what_was_observed[t5-second]`
- `test_security_ids_do_not_depend_on_the_hash_seed`
- `test_selection_entry_refuses[institutional_trades]`
- `test_selection_entry_refuses[margin_trades]`
- `test_selection_entry_refuses[valuations]`
- `test_stored_table_would_have_leaked_the_revision`
- `test_technical_views_are_unchanged`
- `test_the_guard_does_not_read_sql_text_at_all`
- `test_unknown_capability_grants_nothing`
- `test_unknown_capability_name_still_grants_nothing`
- `test_unusable_response_is_not_a_version`
