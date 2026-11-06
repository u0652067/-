# 根因與可重現性

**狀態：PIT 防護部分完成，三項缺口的修正已完成，待獨立審查。**

- 先前三項未關閉缺口（guard 以 SQL 文字比對、AUDIT_ONLY 只保護載體內結果、依賴未鎖定）都已修正並有直接測試；PIT 分支與暫時整合各以五個獨立程序（未設定、0、1、15、39）完整重跑，結果一致。
- 仍標「部分完成」的原因：修正在本機分支與暫時整合，**尚未進入 PR #7、#8、#9**；正式環境沒有部署；第 9 節列出殘餘信任邊界。

## 1. 基準 commit
| 項目 | Commit |
|---|---|
| PIT `claude/pit-institutional` | `940c18fe2112816839378ac6deeac2740e3ec264` |
| main | `cbd07ba6773285cfe12cc49aa014f157542da988` |
| PR #7 `claude/deploy-safety` | `972d9e7c745bee4254f2dbeb4dc7407963b55e93` |
| PR #9 `claude/job-reconciliation` | `85f9457ca8d104e027160b640c58270a36bbd6fa` |
| PR #8 `claude/phase2-research` | `5c894ae386aea8cd6c9e5cfb64c49541dea1e928` |
| 暫時整合合併點（`git worktree`，不推送） | `fded09bbeaee0add4334e212db93acee9c72d1b1` |

整合補丁 `integration_fixes.patch`（8 個檔案）：PR #7、#8、#9 沒有修改。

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

**已改為穩定演算法，不再依賴 seed（先前的修正，仍有效）：** `test_security_ids_do_not_depend_on_the_hash_seed`（4 個獨立程序，各用一個 seed，呼叫真正的 `ensure_securities`，比較 id 順序）與 `test_new_security_ids_follow_code_order_whatever_the_input_order`。**我把這兩項測試放回舊程式碼，兩項都失敗**，證明它們抓得到。第一版的 seed 測試其實只比較 `sorted()`，不是真的測，已換掉。

**其他非決定性的掃描：** 搜尋 `aqt/` 中的 `set(`、集合／字典推導、`hash(`。字串集合只用於成員檢查（`pipeline.py:312` 的 `codes`）；整數集合的走訪順序固定；`repository.py:191` 的 dict 保留插入順序。這是 grep 掃描，**不是證明**。

## 4. Seed 測試矩陣
每次都是獨立程序、全新的測試資料庫：`docker compose --profile test run --rm -T [-e PYTHONHASHSEED=N] test python -m pytest -v --no-header -p no:cacheprovider`。

**PIT 分支（303 項）**

| seed | 結束碼 | 結果 | PASSED | 失敗 | skip／xfail | 測試名單雜湊（前 16 碼） |
|---|---:|---|---:|---:|---:|---|
| 未設定 | 0 | 303 passed, 1 warning in 207.71s (0:03:27) | 303 | 0 | 0 | `f659188347ee29ca` |
| 0 | 0 | 303 passed, 1 warning in 200.72s (0:03:20) | 303 | 0 | 0 | `f659188347ee29ca` |
| 1 | 0 | 303 passed, 1 warning in 199.79s (0:03:19) | 303 | 0 | 0 | `f659188347ee29ca` |
| 15 | 0 | 303 passed, 1 warning in 196.08s (0:03:16) | 303 | 0 | 0 | `f659188347ee29ca` |
| 39 | 0 | 303 passed, 1 warning in 197.31s (0:03:17) | 303 | 0 | 0 | `f659188347ee29ca` |

**暫時整合（PIT + PR #7 + PR #8 + PR #9，379 項）**

| seed | 結束碼 | 結果 | PASSED | 失敗 | skip／xfail | 測試名單雜湊（前 16 碼） |
|---|---:|---|---:|---:|---:|---|
| 未設定 | 0 | 379 passed, 1 warning in 336.81s (0:05:36) | 379 | 0 | 0 | `651850c35e8ec95d` |
| 0 | 0 | 379 passed, 1 warning in 337.68s (0:05:37) | 379 | 0 | 0 | `651850c35e8ec95d` |
| 1 | 0 | 379 passed, 1 warning in 338.22s (0:05:38) | 379 | 0 | 0 | `651850c35e8ec95d` |
| 15 | 0 | 379 passed, 1 warning in 337.71s (0:05:37) | 379 | 0 | 0 | `651850c35e8ec95d` |
| 39 | 0 | 379 passed, 1 warning in 339.54s (0:05:39) | 379 | 0 | 0 | `651850c35e8ec95d` |

- 每個目標的五組 PASSED 測試名單**逐字相同**。
- 完整輸出：`seed_runs_v2/pit/full_seed_*.txt`、`seed_runs_v2/integ/full_seed_*.txt`；命令、起訖時間、commit：`seed_runs_v2/seed_matrix_raw.txt`。
- 第一輪（301 項）與第二輪（舊版 guard）的結果保留在 `seed_runs_v1/`、`seed_runs/`。

## 5. Guard 的新信任邊界與呼叫鏈
**設計：資料集由 SQLAlchemy 的資料表物件辨識，不比對 SQL 文字。** 檔案：`backend/aqt/capability.py`（單一來源）。

```
任何 Engine 的 before_execute(clauseelement)            ← aqt/db.py 匯入時安裝，涵蓋整個行程
  capability.check_construct(clause)
    classify(clause): visitors.iterate 走訪建構物件
      TableClause／Table 節點的 name 在 Dataset 列舉內      → 受限資料集（別名、子查詢、CTE、JOIN、exists、union、DML 都會走到）
      TextClause、非單純字面欄位、DDL                       → 無法分類（raw）
    研究入口內（@guarded）
      受限資料集                                            → 拒絕，任何 capability 都無效
      raw／無法分類                                         → 拒絕（fail closed）
    研究入口外
      受限資料集                                            → 需持有涵蓋該資料集的 capability，否則拒絕
      raw                                                   → 不分類（殘餘，第 9 節）
before_cursor_execute：研究內若 context.compiled 為空（exec_driver_sql 等）→ 拒絕
```
資料集與用途：`Dataset`（三個列舉值）；capability：`INGEST`、`DISPLAY`、`OPERATIONS_METADATA`、`MIGRATION`、`AUDIT_ONLY`，各自只涵蓋自己的資料集；`AUDIT_ONLY` 只由 `@audit_only` 服務取得。

**繞過測試（改寫空白、大小寫、別名、條件、包裝都不能繞過）：**
- `test_other_raw_fragments_inside_research_fail_closed`
- `test_raw_sql_inside_research_fails_closed_whatever_it_says`
- `test_raw_sql_outside_research_is_not_classified__the_documented_residual_gap`
- `test_reflected_table_is_found`
- `test_restricted_dataset_is_found_however_the_statement_is_written`
- `test_the_guard_does_not_read_sql_text_at_all`

- 17 種寫法 × 3 張表：ORM select／count／單欄＋條件／aliased、Core table／alias／子查詢／CTE／JOIN／純量子查詢／exists／union、`table("x")` 小寫／大寫／帶 schema、DELETE、UPDATE；另有反射得到的資料表。研究內與研究外（無 capability）都拒絕。
- 11 種原生 SQL（空白、換行、大小寫、schema、引號、註解、拼接名稱、CTE、完全不相關的 `select 1`）在研究內一律拒絕，連 `exec_driver_sql` 也是。
- `test_the_guard_does_not_read_sql_text_at_all`：值或標籤叫 `margin_trades` 的合法查詢不會被誤擋；換一個無辜的別名名稱仍被擋。
- `fingerprint.py` 改為 Core 建構後在研究內可用，雜湊與舊版原生 SQL 逐字相同（`test_core_fingerprint_equals_the_raw_sql_version`，兩邊的每張表都有資料；刻意改壞一處時該測試失敗）。

## 6. AUDIT_ONLY 的收斂
**稽核只能經由受控的服務 API**（`@audit_only`）：`quality.check_institutional`、`integrity.run_integrity_check`；整合中另有 `reconcile.*`、`table_audit.audit_tables`。

1. 在研究入口內，服務**一律拒絕**執行，即使它根本沒有查詢（例如只讀檔案的 `ledger_verify`）。
2. 服務**只能回傳摘要**：數字、字串、日期、旗標、雜湊，以及它們組成的 list／dict／aqt dataclass。回傳 DataFrame、Series、陣列、ORM 物件、Row、Result、Session、Connection、可呼叫物件（可重用的查詢句柄）、產生器，都會丟 `TypeError`。
3. 回傳的 dict／list 會標記成 `AuditRecord`／`AuditList`；研究入口收到它們（含巢狀於 list、dict、dataclass、aqt 物件）一律拒絕。
4. 序列化：`AuditOnly` 載體不能 pickle；`AuditRecord` 是 dict，可以 `json.dumps`（CLI 需要），這是**刻意保留**的出口，因為內容只是摘要。
5. 哪些模組可以持有哪個 capability 由 `test_only_the_controlled_services_open_restricted_datasets` 固定：新增任何一處都會讓測試失敗。
6. 研究程式不得匯入稽核模組（`test_research_code_does_not_import_audit_modules`）。

**稽核測試：**
- `test_audit_function_is_refused_inside_research_even_without_sql`
- `test_audit_list_cannot_be_handed_to_research`
- `test_audit_only_cannot_be_used_inside_research`
- `test_audit_only_entries_work_through_the_context`
- `test_audit_only_may_read_for_verification`
- `test_audit_read_is_logged_with_the_risk`
- `test_audit_record_cannot_be_handed_to_a_research_entry`
- `test_audit_record_inside_strategy_params_is_refused`
- `test_audit_result_cannot_be_opened_in_research`
- `test_audit_result_cannot_be_passed_to_a_research_entry`
- `test_audit_result_cannot_be_read_around_the_wrapper`
- `test_audit_service_cannot_return_rows_sessions_or_query_handles`
- `test_audit_service_returns_summaries_only`
- `test_integrity_check_is_an_audit_service`
- `test_quality_check_is_an_audit_service`
- `test_research_code_does_not_import_audit_modules`
- `test_research_entry_given_an_audit_result_is_refused`

## 7. 依賴基準
- `backend/requirements.lock`：41 個套件的精確版本，是**目前已安裝、已通過測試**的版本，沒有為此升級任何依賴。
- `Dockerfile`：`FROM python:3.12-slim@sha256:e695ab189fa2d082b1c61c69a6b888a5adeca61ceeccad107b1ed2a125721a9e`；安裝時用 `-c requirements.lock`。
- 驗證：以這份 Dockerfile 重建映像後 `pip freeze` 與鎖定檔**逐行相同**，`pip check` 無問題（`aqt-backend:lockcheck`）。
- 環境：Python 3.12.16 (main, Nov  5 2026, 07:58:20) [GCC 14.2.0]；pip 25.0.1 from /usr/local/lib/python3.12/site-packages/pip (python 3.12)；測試映像 image sha256:e55dd796b2449a5f07fe23e25285aa7ede1d5586b2ce1cc58ed63371f9bb7c7e；postgres:16 sha256:5db6dac2ef5dcff512f4f00a009c3c332b9f2f28f24277175bf3e4a3d02ef83a。
- `requirements.lock` 的 sha256：b86dac072cf7ebaed00b504bc5a6ab3363ebd414a88df6c51518604179243e24。
- 測試：`test_dockerfile_pins_the_base_image_and_installs_with_the_lock`
`test_lockfile_matches_the_environment_the_tests_run_in`（鎖定檔與執行環境的套件逐一相符；Dockerfile 釘住基底映像與鎖定檔）。
- **限制：** 鎖定檔沒有套件雜湊（`--require-hashes`），所以防不了同版本號的內容被替換；基底映像用 digest 釘住。完整套件清單：`seed_runs_v2/env.txt`。

## 8. 測試集合
PIT 分支 303 項、暫時整合 379 項，各五組一致。先前的 225／301 是舊版 guard；新增的是繞過、稽核邊界、指紋等價與鎖定測試，既有測試只改了用原生 SQL 探測受限資料表的寫法（改成 SQLAlchemy 建構）。

## 9. 殘餘信任邊界（如實記錄）
1. **研究入口外的原生 SQL 不分類。** 例如 `text("select * from margin_trades")` 在研究入口外、沒有 capability 時**不會被擋**（`test_raw_sql_outside_research_is_not_classified__the_documented_residual_gap` 直接記錄了這點）。補償：研究入口內拒絕所有原生 SQL；靜態測試限制哪些模組可以提到這三張表、哪些可以持有 capability。
2. **未標記的研究程式**：若新的研究入口忘了 `@guarded`，又用原生 SQL，擋不到。
3. **原生 DBAPI 游標、`psql`、有資料庫權限的人**不經過任何 SQLAlchemy 事件。真正的封鎖需要資料庫層：研究用另一個沒有這三張表權限的資料庫角色。這需要 migration／帳號變更，**未授權、未做**。
4. **宣告型的 capability 是程式內約定**，不是資料庫權限；`AuditRecord` 可以被轉成普通 dict 後交給別的程式（Python 無法阻止記憶體複製），所以限制收斂在：服務只回傳摘要、研究內拒絕稽核服務、固定哪些模組能開啟這些資料集。
5. **稽核結果寫回資料庫的出口**：`quality.check_institutional` 的結果存進 `data_quality_issues`（研究會讀它來決定可交易性）。這是從受限資料導出的旗標，不是原始值；它是否阻擋回測由分類規則決定，這次沒有改。
6. **API**：`/api/stocks/{code}/institutional?purpose=display` 仍會回傳原始值（帶 `X-PIT-Not-For-Research` 標頭與 `pit_warning`）；行程外的使用者無法控制。
7. **鎖定檔沒有套件雜湊。**
8. **五組一致不是證明沒有其他非決定性。**
9. **修正未進入 PR #7、#8、#9，正式環境沒有部署。**
