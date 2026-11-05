# 根因與可重現性

**狀態：PIT 防護已完成，待獨立審查**——條件是 B 訂的：所有 seed 的獨立完整測試一致通過，且 AUDIT_ONLY 邊界有直接測試。兩項都成立。下面的「剩餘不確定性」不因此消失。

## 1. 暫時整合的確切基準
| 項目 | Commit |
|---|---|
| PIT `claude/pit-institutional` | `b67ea7611c75e4182fdf647f1112fb6ac4824b3b` |
| main | `cbd07ba6773285cfe12cc49aa014f157542da988` |
| PR #7 `claude/deploy-safety` | `972d9e7c745bee4254f2dbeb4dc7407963b55e93` |
| PR #9 `claude/job-reconciliation` | `85f9457ca8d104e027160b640c58270a36bbd6fa` |
| PR #8 `claude/phase2-research` | `5c894ae386aea8cd6c9e5cfb64c49541dea1e928` |
| 暫時整合合併點（`git worktree`，已不推送） | `54a4d23697fc2af75480747c9d3fabd8a9528308` |

整合補丁 `integration_fixes.patch` 只含 8 個檔案；PR #7、#8、#9 沒有修改。

## 2. 六項失敗的 traceback
發生於 PIT `9a886ff` 合併 PR #9 `85f9457`。完整輸出：`21_six_failures_full_tracebacks.txt`。以下是每項的失敗段落（已略去 alembic 啟動訊息）。

### 1. `test_dataview_refuses_direct_and_indirect_reads[institutional_trades]`（PIT，hash-seed）

```
engine = Engine(postgresql+psycopg://postgres:***@testdb:5432/aqt_test)
market = <tests.fixtures.factory.Market object at 0x7984458c2d20>
monkeypatch = <_pytest.monkeypatch.MonkeyPatch object at 0x798445b21310>
table = 'institutional_trades'

    @pytest.mark.parametrize("table", TABLES)
    def test_dataview_refuses_direct_and_indirect_reads(engine, market, monkeypatch, table):
        with session_scope(engine) as s:
            view = DataView(s, market.dates[3])
            _refused(lambda: view.stored_dataset(table), table)
            monkeypatch.setattr(DataView, "_pit_factors", lambda self, *a: _probe(s, table))
>           _refused(lambda: view.history([1], 5), table)

tests/test_observed_pit.py:226: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

fn = <function test_dataview_refuses_direct_and_indirect_reads.<locals>.<lambda> at 0x79844616ba60>
table = 'institutional_trades'

    def _refused(fn, table):
>       with pytest.raises(observed.DatasetNotAllowed) as e:
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
E       Failed: DID NOT RAISE DatasetNotAllowed

tests/test_observed_pit.py:163: Failed
---------------------------- Captured stderr setup -----------------------------
```

### 2. `test_dataview_refuses_direct_and_indirect_reads[margin_trades]`（PIT，hash-seed）

```
engine = Engine(postgresql+psycopg://postgres:***@testdb:5432/aqt_test)
market = <tests.fixtures.factory.Market object at 0x798446183a40>
monkeypatch = <_pytest.monkeypatch.MonkeyPatch object at 0x798445c13890>
table = 'margin_trades'

    @pytest.mark.parametrize("table", TABLES)
    def test_dataview_refuses_direct_and_indirect_reads(engine, market, monkeypatch, table):
        with session_scope(engine) as s:
            view = DataView(s, market.dates[3])
            _refused(lambda: view.stored_dataset(table), table)
            monkeypatch.setattr(DataView, "_pit_factors", lambda self, *a: _probe(s, table))
>           _refused(lambda: view.history([1], 5), table)

tests/test_observed_pit.py:226: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

fn = <function test_dataview_refuses_direct_and_indirect_reads.<locals>.<lambda> at 0x79844569d9e0>
table = 'margin_trades'

    def _refused(fn, table):
>       with pytest.raises(observed.DatasetNotAllowed) as e:
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
E       Failed: DID NOT RAISE DatasetNotAllowed

tests/test_observed_pit.py:163: Failed
---------------------------- Captured stderr setup -----------------------------
```

### 3. `test_dataview_refuses_direct_and_indirect_reads[valuations]`（PIT，hash-seed）

```
engine = Engine(postgresql+psycopg://postgres:***@testdb:5432/aqt_test)
market = <tests.fixtures.factory.Market object at 0x798445b828d0>
monkeypatch = <_pytest.monkeypatch.MonkeyPatch object at 0x7984456b9070>
table = 'valuations'

    @pytest.mark.parametrize("table", TABLES)
    def test_dataview_refuses_direct_and_indirect_reads(engine, market, monkeypatch, table):
        with session_scope(engine) as s:
            view = DataView(s, market.dates[3])
            _refused(lambda: view.stored_dataset(table), table)
            monkeypatch.setattr(DataView, "_pit_factors", lambda self, *a: _probe(s, table))
>           _refused(lambda: view.history([1], 5), table)

tests/test_observed_pit.py:226: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

fn = <function test_dataview_refuses_direct_and_indirect_reads.<locals>.<lambda> at 0x7984456cea20>
table = 'valuations'

    def _refused(fn, table):
>       with pytest.raises(observed.DatasetNotAllowed) as e:
             ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
E       Failed: DID NOT RAISE DatasetNotAllowed

tests/test_observed_pit.py:163: Failed
---------------------------- Captured stderr setup -----------------------------
```

### 4. `test_a_changed_row_makes_the_outcome_incomplete`（PR #9，hash-seed）

```
engine = Engine(postgresql+psycopg://postgres:***@testdb:5432/aqt_test)
stuck = (5, <tests.fixtures.factory.Market object at 0x798444490d40>)
tmp_path = PosixPath('/tmp/pytest-of-aqt/pytest-0/test_a_changed_row_makes_the_o0')

    def test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day(engine, stuck, tmp_path):
        job, m = stuck
        with engine.begin() as c:
            c.execute(text("UPDATE daily_prices SET close = close + 1 WHERE trade_date=:d "
                           "AND security_id=(SELECT min(security_id) FROM daily_prices)"), {"d": m.dates[3]})
        ev = reconcile.verify_daily_job(engine, job)
>       assert ev["outcome"] == "DATA_INCOMPLETE" and sum(d["value_mismatches"] for d in ev["datasets"]) == 1
E       AssertionError: assert ('DATA_COMPLETE' == 'DATA_INCOMPLETE'
E         
E         - DATA_INCOMPLETE
E         ?      --
E         + DATA_COMPLETE)

tests/test_reconciliation.py:85: AssertionError
---------------------------- Captured stderr setup -----------------------------
```

### 5. `test_reconciliation_never_lets_data_in_before_it_was_known`（PR #9，hash-seed）

```
engine = Engine(postgresql+psycopg://postgres:***@testdb:5432/aqt_test)
stuck = (5, <tests.fixtures.factory.Market object at 0x7984480009b0>)

    def test_reconciliation_never_lets_data_in_before_it_was_known(engine, stuck):
        """Readiness says whether a run may start. What a run can read is still limited by available_at / known_at."""
        from datetime import time
    
        from aqt.data.pit import at_tpe
        from aqt.data.tradability import blocked_securities
        from aqt.models import DataQualityIssue, Security
        from aqt.research.dataview import DataView
        job, m = stuck
        day = m.dates[3]
        q = ("SELECT count(*), max(available_at) FROM {t} WHERE trade_date=:d")
        tables = ("daily_prices", "institutional_trades", "margin_trades", "valuations")
    
        def stamps():
            with engine.connect() as c:
                return [tuple(c.execute(text(q.format(t=t)), {"d": day}).one()) for t in tables] + [
                    tuple(c.execute(text("SELECT count(*), max(known_at), max(effective_at) FROM data_quality_issues")).one())]
        before = stamps()
        with session_scope(engine) as s:
            sid = s.query(Security.id).first()[0]
            s.add(DataQualityIssue(check_name="manual", severity="ERROR", dataset="daily_prices", security_id=sid,
                                   trade_date=day, detail={}, blocks_backtest=True, classification="X",
                                   known_at=at_tpe(day, time(20, 0)), effective_at=at_tpe(day, time(20, 0)),
                                   detection_method="POST_HOC_MANUAL"))
        before = stamps()
        reconcile.record(engine, job, "checked", "tester")
        assert stamps() == before  # recording changes no availability stamp
        with engine.begin() as c:
            c.execute(text("UPDATE daily_prices SET available_at=:t WHERE trade_date=:d"),
                      {"t": at_tpe(day, time(19, 0)), "d": day})
        with session_scope(engine) as s:
            early = DataView(s, day, time(18, 0))
            assert day not in set(early.history([sid], 5)["d"])  # 18:00 decision cannot see a 19:00 price
>           assert day in set(DataView(s, day, time(19, 0)).history([sid], 5)["d"])
E           assert datetime.date(2024, 1, 5) in set()
E            +  where set() = set(Series([], Name: d, dtype: object))

tests/test_reconciliation.py:388: AssertionError
---------------------------- Captured stderr setup -----------------------------
```

### 6. `test_only_the_named_operational_modules_mention_the_tables`（PIT，boundary）

```
def test_only_the_named_operational_modules_mention_the_tables():
        """Anything new that touches these tables has to be added here on purpose, with a capability."""
        allowed = {"api/main.py", "data/pipeline.py", "data/repository.py", "data/quality.py", "data/integrity.py",
                   "data/pit.py", "capability.py"}
        names = re.compile(r"\b(InstitutionalTrade|MarginTrade|Valuation|institutional_trades|margin_trades|valuations)\b")
        hits = set()
        for r, _, fs in os.walk(os.path.join(BACKEND, "aqt")):
            for f in fs:
                p = os.path.join(r, f)
                rel = os.path.relpath(p, os.path.join(BACKEND, "aqt")).replace(os.sep, "/")
                if f.endswith(".py") and not rel.startswith("models/") and names.search(open(p, encoding="utf-8").read()):
                    hits.add(rel)
>       assert hits - allowed == set()
E       AssertionError: assert {'data/reconcile.py'} == set()
E         
E         Extra items in the left set:
E         'data/reconcile.py'
E         
E         Full diff: (-: missing in left side, +: extra in left side)
E         - set()
E         + {
E         +     'data/reconcile.py',
E         + }

tests/test_observed_pit.py:349: AssertionError
__ test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day __

engine = Engine(postgresql+psycopg://postgres:***@testdb:5432/aqt_test)
stuck = (5, <tests.fixtures.factory.Market object at 0x798444490d40>)
tmp_path = PosixPath('/tmp/pytest-of-aqt/pytest-0/test_a_changed_row_makes_the_o0')

    def test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day(engine, stuck, tmp_path):
        job, m = stuck
        with engine.begin() as c:
            c.execute(text("UPDATE daily_prices SET close = close + 1 WHERE trade_date=:d "
                           "AND security_id=(SELECT min(security_id) FROM daily_prices)"), {"d": m.dates[3]})
        ev = reconcile.verify_daily_job(engine, job)
>       assert ev["outcome"] == "DATA_INCOMPLETE" and sum(d["value_mismatches"] for d in ev["datasets"]) == 1
E       AssertionError: assert ('DATA_COMPLETE' == 'DATA_INCOMPLETE'
E         
E         - DATA_INCOMPLETE
E         ?      --
E         + DATA_COMPLETE)

tests/test_reconciliation.py:85: AssertionError
---------------------------- Captured stderr setup -----------------------------
```

## 3. 五項 hash-seed 問題
**根因（五項相同）：** `repository.ensure_securities` 用 Python `set` 決定新股票的寫入順序（main 的 `backend/aqt/data/repository.py` 第 78 行）。字串的雜湊值隨 `PYTHONHASHSEED` 變動，所以全新資料庫裡 `securities.id` 的編號順序隨之變動。

**最小重現（不需資料庫）：** `hash_seed_repro.py`。同一份輸入，每個 seed 的第一檔不同：

| seed | 新股票寫入順序（由 set 走訪） |
|---|---|
| 0 | 0050, 2330, 1234, 9999, 6488, 2317 |
| 1 | 2317, 1234, 6488, 0050, 9999, 2330 |
| 15 | 9999, 6488, 1234, 2317, 2330, 0050 |
| 39 | 2317, 0050, 9999, 2330, 6488, 1234 |

**每項失敗的重現：** 在整合工作區 `PYTHONHASHSEED=15`（或 39）執行該測試，id 1 剛好是沒有收盤價的 `1234`。30 個種子掃描：只有 15、39 失敗，其餘 28 個通過。

| 項 | 測試 | 重現 | 失敗位置 | 影響 |
|---|---|---|---|---|
| 1～3 | `test_dataview_refuses_direct_and_indirect_reads` ×3 | `PYTHONHASHSEED=15 pytest "tests/test_observed_pit.py::test_dataview_refuses_direct_and_indirect_reads[margin_trades]"` | 測試呼叫 `history([1], 5)`；股票 1 無收盤價，`history` 提早回空表，沒走到 `_pit_factors` | **只有測試**：測試硬寫股票 id |
| 4 | `test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day` | 整合 + seed 15 | `UPDATE ... close + 1` 對 NULL 無效，改到 0 列 | **只有測試** |
| 5 | `test_reconciliation_never_lets_data_in_before_it_was_known` | 整合 + seed 15 | 以 id 最小的股票找價格，空集合 | **只有測試** |

**根因本身是否影響產品行為：會，但只在「從零重建資料庫」時。**
- `securities.id` 是資料指紋的輸入：`research/fingerprint.py` 的雜湊字串包含 `security_id`，所以相同的市場資料在不同種子重建的資料庫上，`data_version_hash` 不同。
- 策略排序用 `(-報酬, security_id)` 破平手（`strategies.py` 第 106 行），id 不同時，平手的選股結果可能不同。
- **正式庫不受影響：** id 已在實際回補時固定，備份與還原會保留；正式庫沒有重建。
- 修正：新股票改按 `(code, name, market)` 排序寫入，這一次批次內 id 依代號順序。只修在 PIT 分支（`repository.py`），**main 與 PR #7、#8、#9 沒有**。

**已改為穩定演算法，不再依賴 seed：** `test_security_ids_do_not_depend_on_the_hash_seed`（4 個獨立程序，各用一個 seed，呼叫真正的 `ensure_securities`，比較 id 順序）與 `test_new_security_ids_follow_code_order_whatever_the_input_order`。**我把這兩項測試放回舊程式碼，兩項都失敗**，證明它們抓得到。第一版的 seed 測試其實只比較 `sorted()`，不是真的測，已換掉。

**其他非決定性的掃描：** 搜尋 `aqt/` 中的 `set(`、集合／字典推導、`hash(`。字串集合只用於成員檢查（`pipeline.py:312` 的 `codes`）；整數集合的走訪順序固定；`repository.py:191` 的 dict 保留插入順序。這是 grep 掃描，**不是證明**。

## 4. Seed 測試矩陣
每次都是獨立程序、全新的測試資料庫（`docker compose --profile test run --rm -T [-e PYTHONHASHSEED=N] test python -m pytest -v --no-header -p no:cacheprovider`），在 `git worktree` 的暫時整合上執行。

| seed | 結束碼 | 結果 | PASSED 數 | 失敗 | skip／xfail | 測試名單雜湊（前 16 碼） |
|---|---:|---|---:|---:|---:|---|
| 未設定 | 0 | 301 passed, 1 warning in 341.96s (0:05:41) | 301 | 0 | 0 | `d895643fdc489cd0` |
| 0 | 0 | 301 passed, 1 warning in 341.31s (0:05:41) | 301 | 0 | 0 | `d895643fdc489cd0` |
| 1 | 0 | 301 passed, 1 warning in 331.31s (0:05:31) | 301 | 0 | 0 | `d895643fdc489cd0` |
| 15 | 0 | 301 passed, 1 warning in 345.81s (0:05:45) | 301 | 0 | 0 | `d895643fdc489cd0` |
| 39 | 0 | 301 passed, 1 warning in 338.49s (0:05:38) | 301 | 0 | 0 | `d895643fdc489cd0` |

- 五組的 PASSED 測試名稱清單**逐字相同**（`ids_identical.txt`）。
- 完整輸出：`seed_runs/full_seed_unset.txt`、`full_seed_0.txt`、`full_seed_1.txt`、`full_seed_15.txt`、`full_seed_39.txt`；命令與結果：`seed_matrix_raw.txt`。
- 第一輪（301 項，當時的 seed 測試較弱，只比較 `sorted()`）的結果保留在 `seed_runs_v1/`，同樣五組一致。
- **環境：** Python 3.12.16 (main, Nov  5 2026, 07:58:20) [GCC 14.2.0]；測試映像 `sha256:188f1236c5a9a75e0ca19b50dbf2d608a88c68d0935c6d00b937aae10502956a`；PostgreSQL 映像 `postgres:16 sha256:5db6dac2ef5dcff512f4f00a009c3c332b9f2f28f24277175bf3e4a3d02ef83a`。
- **依賴鎖定：** 專案**沒有鎖定檔**，`Dockerfile` 用 `>=` 範圍安裝。這次的實際版本是映像建置當下 `pip freeze` 的結果（41 個套件，見 `seed_runs/env.txt`）。日後重建映像可能解析到不同版本。

## 5. 呼叫鏈
```
研究入口（@guarded，aqt/capability.py）
  run_backtest → Backtester.run / evaluation.out_of_sample / walk_forward / run_and_save / dry_run.main
  universe.build_universe / fundamentals.latest_statements_as_of / DataView.*  / factors.run_study（整合）
    └─ guarded 包裝：
         1. _carries_audit(參數)  ← 參數裡有 AuditOnly / AuditRecord（含巢狀、dataclass、aqt 物件）→ 拒絕
         2. research_guard()  →  _RESEARCH = True
         3. 之後任何 SQL → Engine before_cursor_execute → check_statement
              SQL 提到三張表  →  _RESEARCH 為真  →  DatasetNotAllowed（含 PIT revision-time risk）

稽核入口（@audit_only）
  reconcile.verify_daily_job / ledger_verify / ledger_append、table_audit.audit_tables（整合）
    └─ audit_only 包裝：
         1. _RESEARCH 為真 → 拒絕（即使沒有任何 SQL，例如 ledger_verify 只讀檔案）
         2. capability("AUDIT_ONLY") → 記錄「PIT revision-time risk 仍在這份資料」
         3. 回傳值若是 dict → AuditRecord（研究入口收到會拒絕）

營運（ingest、API 顯示、quality、integrity）
  capability("INGEST"/"DISPLAY"/"OPERATIONS_METADATA"/"AUDIT_ONLY")，只開自己的表；研究內一律無效
```

## 6. 測試
**研究拒絕（整合 35 項以上，名單與輸出）：** `25_research_refusal_tests.txt`。
**稽核允許與邊界（直接測試）：**
- `test_audit_only_may_read_for_verification`
- `test_audit_only_entries_work_through_the_context`
- `test_audit_only_cannot_be_used_inside_research`
- `test_audit_result_cannot_be_opened_in_research`
- `test_audit_result_cannot_be_passed_to_a_research_entry`
- `test_audit_result_cannot_be_read_around_the_wrapper`
- `test_research_entry_given_an_audit_result_is_refused`
- `test_audit_function_is_refused_inside_research_even_without_sql`
- `test_audit_record_cannot_be_handed_to_a_research_entry`
- `test_audit_record_inside_strategy_params_is_refused`
- `test_audit_read_is_logged_with_the_risk`
- `test_research_code_does_not_import_audit_modules`
- `test_audit_only_verifies_raw_data_and_ledger` （只在整合）
- `test_strategy_context_cannot_reach_audit_data` （只在整合）
- `test_selection_context_cannot_reach_audit_data` （只在整合）
- `test_factor_context_cannot_reach_audit_data` （只在整合）
- `test_reconcile_result_cannot_be_passed_to_research_entries` （只在整合）
- `test_reconcile_audit_entry_is_allowed_and_refused_in_research` （只在整合）
- `test_table_audit_entry_is_allowed_and_refused_in_research` （只在整合）

## 7. 剩餘不確定性
1. **修正尚未進入 PR #7、#8、#9。** `reconcile.py`、`table_audit.py` 的 `@audit_only`、`factors.run_study` 的 `@guarded`、PR #9 兩項不穩定測試、PR #8 測試資料、`0006` 改接 `0005a`，全在 `integration_fixes.patch`。
2. **產品上的 id 順序修正也只在 PIT 分支。**
3. **`AuditOnly`／`AuditRecord` 只保護仍裝在載體裡的結果。** 值被取出成普通物件後無法追蹤；防線是研究程式不得匯入稽核模組的靜態測試。
4. **Guard 比對 SQL 文字。** 經由資料庫 view、函式、動態 SQL 查詢擋不到；`psql` 不經過它；capability 是程式內約定，不是資料庫權限。
5. **只測了 5 組執行。** 一致不等於證明沒有其他非決定性，只是沒有觀察到。
6. **依賴未鎖定。**
7. **正式環境沒有這些防護**：分支未合併，業務表仍是覆寫式，版本化 migration 未授權。
8. **PIT 分支單獨**沒有跑 seed 矩陣，矩陣只跑在整合上。
