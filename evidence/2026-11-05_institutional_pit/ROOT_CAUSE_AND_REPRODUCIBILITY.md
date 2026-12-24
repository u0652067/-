# 根因與可重現性

**狀態：PIT 防護部分完成：正常研究路徑已無繞過入口，待獨立審查（對同一程序中惡意程式碼無法隔離；未整合至 PR #7／#8／#9 前不可宣稱正式防護）。**

邊界設計、被封裝的入口、繞過測試與威脅模型在 `THREAT_MODEL_AND_BOUNDARY.md`。本檔記錄基準 commit、失敗根因、seed 矩陣與環境重建。

## 1. 基準 commit
| 項目 | Commit |
|---|---|
| PIT `claude/pit-institutional` | `34e672155a6fac5fc2b2480326f89c2e1b646813` |
| main | `cbd07ba6773285cfe12cc49aa014f157542da988` |
| PR #7 `claude/deploy-safety` | `972d9e7c745bee4254f2dbeb4dc7407963b55e93` |
| PR #9 `claude/job-reconciliation` | `85f9457ca8d104e027160b640c58270a36bbd6fa` |
| PR #8 `claude/phase2-research` | `5c894ae386aea8cd6c9e5cfb64c49541dea1e928` |
| 暫時整合合併點（`git worktree`，不推送） | `d602d11dcbb431eeb28861d82169e741a7830140` |

整合補丁 `integration_fixes.patch`（10 個程式檔案）：含手動衝突處理（`cli.py`、`engine.py`、`dataview.py`、`evaluation.py`），加上讓 `reconcile`／`table_audit` 成為稽核服務、`factors.run_study` 成為研究入口等修正。PR #7、#8、#9 沒有修改。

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
每次都是獨立程序、全新的測試資料庫：`docker compose --profile test run --rm -T [-e PYTHONHASHSEED=N] test python -m pytest -v --no-header -p no:cacheprovider`。執行前的工作樹：PIT `34e672155a6f`、整合 `d602d11dcbb4`（含補丁）。

**PIT 分支（325 項）**

| seed | 結束碼 | 結果 | PASSED | 失敗 | skip／xfail | 測試名單雜湊（前 16 碼） |
|---|---:|---|---:|---:|---:|---|
| 未設定 | 0 | 325 passed, 1 warning in 209.02s (0:03:29) | 325 | 0 | 0 | `f9eec7998b7dfcfb` |
| 0 | 0 | 325 passed, 1 warning in 204.55s (0:03:24) | 325 | 0 | 0 | `f9eec7998b7dfcfb` |
| 1 | 0 | 325 passed, 1 warning in 204.99s (0:03:24) | 325 | 0 | 0 | `f9eec7998b7dfcfb` |
| 15 | 0 | 325 passed, 1 warning in 203.94s (0:03:23) | 325 | 0 | 0 | `f9eec7998b7dfcfb` |
| 39 | 0 | 325 passed, 1 warning in 204.75s (0:03:24) | 325 | 0 | 0 | `f9eec7998b7dfcfb` |

**暫時整合（PIT + PR #7 + PR #8 + PR #9，401 項）**

| seed | 結束碼 | 結果 | PASSED | 失敗 | skip／xfail | 測試名單雜湊（前 16 碼） |
|---|---:|---|---:|---:|---:|---|
| 未設定 | 0 | 401 passed, 1 warning in 347.53s (0:05:47) | 401 | 0 | 0 | `4b68076db766e270` |
| 0 | 0 | 401 passed, 1 warning in 346.87s (0:05:46) | 401 | 0 | 0 | `4b68076db766e270` |
| 1 | 0 | 401 passed, 1 warning in 345.05s (0:05:45) | 401 | 0 | 0 | `4b68076db766e270` |
| 15 | 0 | 401 passed, 1 warning in 346.54s (0:05:46) | 401 | 0 | 0 | `4b68076db766e270` |
| 39 | 0 | 401 passed, 1 warning in 345.77s (0:05:45) | 401 | 0 | 0 | `4b68076db766e270` |

- 每個目標的五組 PASSED 測試名單**逐字相同**。
- 完整輸出：`seed_runs_v3/pit/full_seed_*.txt`、`seed_runs_v3/integ/full_seed_*.txt`；命令、起訖時間、commit：`seed_runs_v3/seed_matrix_raw.txt`。
- 上一輪（舊版 guard）的結果保留在 `seed_runs_v2/`。

## 5. 環境重建證據
| 項目 | 結果 |
|---|---|
| 基底映像 | `python:3.12-slim@sha256:e695ab189fa2d082b1c61c69a6b888a5adeca61ceeccad107b1ed2a125721a9e`（以 digest 釘住） |
| Python | Python 3.12.16 (main, Nov  5 2026, 07:58:20) [GCC 14.2.0] |
| 鎖定檔 | `backend/requirements.lock`：41 個套件，每個都有 sha256（共 41 個雜湊），sha256 `00b637bcf4eeca3c10d70712f6a867f04373797a663be2fc8e40839b1df0fb7b`。版本是**已安裝且已通過測試**的版本，沒有升級任何依賴 |
| 安裝方式 | Dockerfile：`pip install --no-cache-dir --require-hashes -r requirements.lock`（不再有未釘住的套件清單） |
| 從零重建 | `docker build --no-cache` 後 `pip freeze` 與測試環境**逐行相同**，`pip check` 無問題 |
| 竄改測試 | 把其中一個雜湊改錯（同版本號），建置**失敗**（`pip` 拒絕）：`ERROR: failed to build: failed to solve: process "/bin/sh -c pip install --no-cache-dir --require-hashes -r requirements.lock" did not complete succes` |
| 測試環境與鎖定檔 | `test_lockfile_matches_the_environment_the_tests_run_in`：執行測試的環境套件與鎖定檔逐一相符；`test_every_locked_package_carries_a_content_hash`；`test_dockerfile_pins_the_base_image_and_installs_with_the_lock` |
| 測試映像 | image sha256:c882a18d5c87de57c22b2dbc73619c557bdadae938408fde29400c9db94ee660；postgres:16 sha256:5db6dac2ef5dcff512f4f00a009c3c332b9f2f28f24277175bf3e4a3d02ef83a |

**限制：** 雜湊是 linux/amd64、CPython 3.12 的 wheel；其他平台會建置失敗（fail closed），要刻意重新產生。基底映像的 digest 對應「2026-11-05 的 python:3.12-slim」，若該 digest 被登錄庫移除就無法重建，要另存映像。**不可重現風險：** 基底映像裡的作業系統套件（apt）版本在該 digest 內固定，但沒有另外記錄清單。
