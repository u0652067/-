# PIT + PR #9 整合的 6 項失敗

> 更完整的 traceback、重現與 seed 矩陣見 `ROOT_CAUSE_AND_REPRODUCIBILITY.md`。本檔的 277／206 等數字是當時的版本，現況是 301。

狀態：**六項都查明並處理，修正後全部通過。** 沒有使用 skip、xfail，也沒有放寬 assertion、移除測試。

## 涉及的 commit
失敗發生在 PIT `9a886ff`（程式 `a13988c`）合併 PR #9 `85f9457`。完整 traceback：`integration_pit_plus_pr9_test_output_full.txt`，pytest 每項的 FAILURES 區段都在裡面。

## 根因 1：測試假設「id 最小的股票一定有價格」（5 項）
`ensure_securities` 用 Python `set` 走訪新股票，`set` 的順序隨 `PYTHONHASHSEED` 變動，所以 `securities.id=1` 每次執行可能不同。合成資料裡的 `1234` 沒有任何收盤價。id 1 剛好是它時，這 5 項就失敗。

**證明：** 在整合工作區用固定種子跑這 3 組測試，30 個種子裡，種子 15、39 的 id 1 是 `1234`（收盤價 0 筆），3 項全部失敗；其餘 28 個種子 id 1 是有價格的股票，3 項全部通過。單獨執行時失敗不重現，也是這個原因。

**與 guard 無關。** 這是既有的不穩定測試，PIT 與 PR #9 各自單跑也可能失敗，所以先前的 186、206、180 通過都依賴當次種子。

| 測試 | 預期 | 實際 | 處置 |
|---|---|---|---|
| `test_dataview_refuses_direct_and_indirect_reads[institutional_trades]` | `history` 走到讀取因子的步驟並被拒絕 | 股票沒有收盤價，`history` 提早回傳空表，`DID NOT RAISE` | 測試改用有收盤價的股票。斷言不變。在 PIT 分支修正 |
| 同上 `[margin_trades]` | 同上 | 同上 | 同上 |
| 同上 `[valuations]` | 同上 | 同上 | 同上 |
| `test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day` | 改一列後結論是 `DATA_INCOMPLETE` | `UPDATE` 改到 0 列，`close + 1` 遇到 NULL 沒有列被改，結論 `DATA_COMPLETE` | 測試改選有收盤價的股票。斷言不變。PR #9 已凍結，只放在整合修正 |
| `test_reconciliation_never_lets_data_in_before_it_was_known` | 19:00 能看到當日價格 | 股票沒有價格，空集合 | 同上 |

種子 15、39 在修正後完整跑過，都通過。

## 根因 2：新的預設拒絕與 PR #9 新程式（1 項）
| 測試 | 預期 | 實際 | 處置 |
|---|---|---|---|
| `test_only_the_named_operational_modules_mention_the_tables` | 只有名單內模組提到三張表 | 多了 `data/reconcile.py` | 這是真的界線問題，測試抓對了。`reconcile.py` 列入名單並用 `@audit_only`；`table_audit.py` 同理 |

另外 `reconcile.py`、`table_audit.py` 在正式環境沒有 capability 時會被拒絕。先前測試沒抓到，是因為舊測試帶 `TEST_HARNESS`。整合時新增 `test_reconcile_audit_entry_is_allowed_and_refused_in_research`、`test_table_audit_entry_is_allowed_and_refused_in_research`，都不帶 harness。

## 整合基準
| 分支 | Commit |
|---|---|
| PIT `claude/pit-institutional` | `5bc128c95e32525c6c6a3be24f91d9bd802ac191` |
| PR #9 `claude/job-reconciliation`（含 PR #7） | `85f9457ca8d104e027160b640c58270a36bbd6fa` |
| PR #7 `claude/deploy-safety` | `972d9e7c745bee4254f2dbeb4dc7407963b55e93` |
| PR #8 `claude/phase2-research` | `5c894ae386aea8cd6c9e5cfb64c49541dea1e928` |
| main | `cbd07ba6773285cfe12cc49aa014f157542da988` |
| 暫時整合合併點（已丟棄，未推送） | `821ff8f78942abd2a21fc1dc1b0dbad7cfd8184d` |

## 與凍結分支的設計衝突與最小修正
以下都在 `integration_fixes.patch`，**只在暫時整合工作區套用，PR #7、#8、#9 沒有修改。**

| 衝突 | 最小修正 | 是否改變原本意義 |
|---|---|---|
| PR #9 `reconcile.py` 要讀三張表 | `verify_daily_job` 加 `@audit_only` | 否，查核內容與結果不變 |
| PR #7 `table_audit.py` 要讀全部資料表 | `audit_tables` 加 `@audit_only` | 否 |
| PR #9 測試假設第一檔有價格 | 兩處改用有收盤價的股票 | 否，斷言不變 |
| PR #9 的 `check_readiness` 要求視窗，PR #8 測試的 `READY` 沒有 `window` | PR #8 測試的 `READY` 加 `window` | 否，只改測試資料 |
| PR #8 `0006` 接在 `0005`，與 `0005a` 形成兩個 head | `down_revision` 改 `0005a` | 否，但 migration 順序改變，要重新演練 |
| `cli.py`、`evaluation.py`、`CHANGELOG.md`、`TASKS.md`、`MIGRATION_PLAN` 合併衝突 | 手動解 | `@guarded` 要放對函式，`research-registry` 的 `with session_scope` 不能遺失 |

## 根本問題的後續
`ensure_securities` 的順序不固定不會影響資料正確性，但會讓測試不穩定。這次沒有改它，只修測試的假設。
