# 測試集合差異

| 分支／commit | 測試數 | 組成 |
|---|---:|---|
| main | 138 | 基準 |
| PIT 第一版 | 151 | main + 13 |
| PR #7 | 153 | main + 15 |
| PR #8 | 154 | main + 16 |
| PR #9 | 180 | PR #7 + 27 |
| PIT `3ecbeb3` | 186 | main + 48 |
| PIT 本版 | 206 | main + 68 |
| 暫時整合 PIT + PR #8 | 230 | 206 + PR #8 16 + 整合測試 8 |
| 暫時整合 PIT + PR #9 | 248 | **6 項失敗**，見下 |

PIT 分支基於 main，不含 PR #7、#8、#9 的測試，所以不是 170 或 180。

## 確認沒有假綠
- main 的 138 項全部在 PIT 分支，0 項遺漏。
- 206 PASSED，0 skipped，0 xfail。
- 既有測試修改 2 處：`conftest.py` 新增 `TEST_HARNESS`（只存在測試行程），讓舊測試可檢查這些表；`test_api_scheduler.py` 的 API 網址加 `purpose=display`。`test_observed_pit.py` 不使用 harness，和正式環境一樣預設拒絕。

## PIT + PR #9 整合的 6 項失敗
原始輸出：`integration_pit_plus_pr9_test_output_full.txt`。

| 測試 | 原因 |
|---|---|
| `test_only_the_named_operational_modules_mention_the_tables` | `reconcile.py` 不在名單，確實要接 capability |
| `test_dataview_refuses_direct_and_indirect_reads`（3 項） | `history([1], 5)` 沒有呼叫到 `_pit_factors`，**原因未查明** |
| `test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day` | **原因未查明** |
| `test_reconciliation_never_lets_data_in_before_it_was_known` | **原因未查明** |

後 5 項看起來與測試假設的第一個 `security_id` 有關，但這只是推測。這不屬於這次範圍，沒有修。

## 新增測試清單
- `test_a_capability_opens_only_its_own_tables[DATA_QUALITY-margin_trades]`
- `test_a_capability_opens_only_its_own_tables[DISPLAY-margin_trades]`
- `test_a_capability_opens_only_its_own_tables[DISPLAY-valuations]`
- `test_a_capability_opens_only_its_own_tables[OPERATIONS_METADATA-valuations]`
- `test_any_query_without_a_capability_refuses[institutional_trades]`
- `test_any_query_without_a_capability_refuses[margin_trades]`
- `test_any_query_without_a_capability_refuses[valuations]`
- `test_api_coverage_exposes_only_range_and_count`
- `test_api_institutional_refuses_by_default_and_labels_display`
- `test_backtest_entry_refuses[institutional_trades]`
- `test_backtest_entry_refuses[margin_trades]`
- `test_backtest_entry_refuses[valuations]`
- `test_dataview_refuses_direct_and_indirect_reads[institutional_trades]`
- `test_dataview_refuses_direct_and_indirect_reads[margin_trades]`
- `test_dataview_refuses_direct_and_indirect_reads[valuations]`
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
- `test_gap_day_is_not_filled_from_a_neighbouring_version`
- `test_history_fetched_later_is_empty_for_past_decisions`
- `test_integrity_direct_call_refuses`
- `test_missing_version_never_falls_back_to_current_value_or_rule_time`
- `test_naive_decision_time_is_refused`
- `test_next_day_sees_the_revision_only_after_it_was_observed`
- `test_no_scanner_exists_yet_outside_the_guard`
- `test_only_the_named_operational_modules_mention_the_tables`
- `test_operations_keep_working_through_their_capability`
- `test_proposed_migration_applies_and_reverts_without_touching_the_chain`
- `test_pure_technical_backtest_still_runs`
- `test_quality_direct_call_refuses`
- `test_repository_direct_write_refuses[institutional]`
- `test_repository_direct_write_refuses[margin]`
- `test_repository_direct_write_refuses[valuation]`
- `test_research_refuses_even_with_a_capability[institutional_trades]`
- `test_research_refuses_even_with_a_capability[margin_trades]`
- `test_research_refuses_even_with_a_capability[valuations]`
- `test_restricted_tables_are_not_read_by_any_research_or_selection_code`
- `test_same_day_decision_sees_only_what_was_observed[t0-expected0]`
- `test_same_day_decision_sees_only_what_was_observed[t1-expected1]`
- `test_same_day_decision_sees_only_what_was_observed[t2-first]`
- `test_same_day_decision_sees_only_what_was_observed[t3-first]`
- `test_same_day_decision_sees_only_what_was_observed[t4-first]`
- `test_same_day_decision_sees_only_what_was_observed[t5-second]`
- `test_selection_entry_refuses[institutional_trades]`
- `test_selection_entry_refuses[margin_trades]`
- `test_selection_entry_refuses[valuations]`
- `test_stored_table_would_have_leaked_the_revision`
- `test_technical_views_are_unchanged`
- `test_unknown_capability_grants_nothing`
- `test_unusable_response_is_not_a_version`
