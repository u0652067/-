# 測試集合差異

**先前的 151，現在的 186，都不是遺漏。** 這個分支基於 main，不含 PR #7、#8、#9 的測試，所以不會是 170 或 180。

| 分支 | 測試數 | 組成 |
|---|---:|---|
| main `cbd07ba` | 138 | 基準 |
| PR #7 | 153 | main + `test_schema_guard.py` 15 |
| PR #8 | 154 | main + `test_research.py` 16 |
| PR #9 | 180 | PR #7 + `test_reconciliation.py` 27 |
| PIT 分支 | 186 | main + `test_observed_pit.py` 48 |

- 151 是上一版：main 138 + 13。這次加入入口封鎖與歷史缺版本測試，增加到 186。
- PR #9 的 180 不是這個分支的上限：兩者都是 main 加上各自新增，彼此獨立。

## 確認沒有假綠
| 檢查 | 結果 |
|---|---|
| main 的 138 項是否全在 PIT 分支 | **是，0 項遺漏** |
| PIT 分支 PASSED 數等於總數 | 是，186 |
| SKIPPED、XFAIL、XPASS | 0 |
| 不在 PIT 分支的測試 | 只有 PR #7、#8、#9 新增的檔案：`test_reconciliation.py` 27, `test_research.py` 16, `test_schema_guard.py` 15 |
| 測試是否抓得到問題 | 是。靜態掃描抓到 `dataview.py` 註解裡的表名；整合時抓到 `@guarded` 放錯函式。另有幾次失敗是測試本身的參數寫錯，修正的是測試 |

完整清單：`test_ids_main_pr7_pr8_pr9_pit.txt`。

## 與 PR #8 的本機整合測試
PIT 分支沒有 `factors.py`，所以因子研究入口要用整合驗證。我在暫時分支合併 PIT 與 `claude/phase2-research`，加上 `factors_guard.patch` 和因子入口測試，跑完後丟棄。沒有修改 PR #8，也沒有 commit。

- 結果：**205 passed，0 failed**（`integration_pit_plus_pr8_test_output_full.txt`）。
- 組成：PIT 186 + PR #8 新增 16 + 因子入口 3。
- 第一次合併時，衝突處理把 `@guarded` 放到 `walk_forward_benchmark` 上，`walk_forward` 失去保護，4 項測試失敗，修正後才通過。這證明測試抓得到，但也代表**真正整合時要逐一確認**。
- `evaluation.py` 與 `CHANGELOG.md` 會有合併衝突。
- 與 PR #7、#9 的整合沒有測試。

## 入口測試清單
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
- `test_guard_ends_with_the_entry_point_and_does_not_block_operations`
- `test_naive_decision_time_is_refused`
- `test_no_scanner_exists_yet_outside_the_guard`
- `test_selection_entry_refuses[institutional_trades]`
- `test_selection_entry_refuses[margin_trades]`
- `test_selection_entry_refuses[valuations]`
