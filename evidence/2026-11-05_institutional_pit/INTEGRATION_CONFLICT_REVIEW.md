# 整合衝突審查（`E:/aqt-integ-pit2`，`tmp/integ-pit2`）

**這是供獨立審查者重查的證據，不是合併或部署的授權。** 本文件只描述已存在的整合 commit，沒有修改任何程式、測試或整合 commit。

整合順序與結果 commit：main `cbd07ba` → PR #7 `972d9e7`（快轉）→ PR #9 `85f9457`（快轉）→ PIT `b2f7b91` 合併為 `60e73f4`（步驟 3）→ PR #8 `5c894ae` 合併為 `db3b1ef`（步驟 4）→ 整合修補 `4d11b6e` → 步驟 5 併入更新後的 PIT `79860d3`（合併為 `1456b7b`，1 個衝突）→ 整合修補 2 `939c3be` → 步驟 6 併入 PIT `9a086b3`（合併 `8055ad6`，1 個文件衝突）→ 整合修補 3 `847a445`（第六輪新增，見「步驟 6 與整合修補 3」）→ 步驟 7 併入 PIT `28d7658`（合併 `c59d3ee`，2 個衝突）→ 整合修補 4 `067a3e6` → 步驟 8 併入 PIT `96f0c06`（合併 `24b54d0`，無衝突，第七輪新增）。三方基準（merge-base）兩次都是 main `cbd07ba6773285cfe12cc49aa014f157542da988`。

重查方式（唯讀）：
```
git -C E:/aqt-integ-pit2 show --cc 60e73f4      # 步驟 3 的衝突解法（與 integration_pit2/conflict_resolution_step3_PIT.diff 相同）
git -C E:/aqt-integ-pit2 show --cc db3b1ef      # 步驟 4
git -C E:/aqt-integ-pit2 diff db3b1ef 4d11b6e   # 整合修補
git -C E:/aqt-integ-pit2 rev-parse <commit>:<path>   # 下表的 blob
```
下表的 blob 是 `git rev-parse <commit>:<path>` 的前 12 碼。「ours」是步驟開始時整合分支的 HEAD，「theirs」是被併入的分支，「result」是合併 commit 的內容，「final」是 `4d11b6e`。

## 8 個衝突
### 步驟 3：PIT 併入（ours `85f9457`＝PR #9，theirs `b2f7b91`＝PIT）
| # | 檔案 | base／ours／theirs → result／final 的 blob |
|---|---|---|
| 1 | `CHANGELOG.md` | `6192548e0139`／`9213e2367519`／`f8812675d1a0` → `b086824aaf89`／（步驟 4 之後）`b1a71e0e50ac` |
| 2 | `backend/aqt/research/engine.py` | `ac2e2eee0cb7`／`fc8c5239e5f1`／`a481c1b88452` → `23e27efadaad`／`90bde118857b` |

**#1 CHANGELOG.md（步驟 3）**
- 衝突：兩邊都在檔案最上面新增條目（PR #9 的 `0.3.4`，PIT 的未發布條目）。
- 採用邏輯：兩邊條目全部保留，PR #9 在前，PIT 在後；只移除衝突標記。
- 可能丟失：無。這是純文字文件。
- 測試：無（文件）。
- 為何安全：不含程式；最終檔案中 PR #9 的 `0.3.4` 在第 3 行，PR #7 的 `0.3.3` 在第 18 行，PIT 條目在第 27、36、41、47 行，PR #8 的 `0.4.0` 在第 77 行（final）。

**#2 engine.py `Backtester.__init__`（步驟 3）**
- ours（PR #9）：`self.readiness = check_readiness(session, config.allow_fundamentals, config.end)`；`self.s, self.strategy, self.cfg = session, strategy, config`。
- theirs（PIT）：先 `session = as_research_session(session)`，`self.readiness = check_readiness(session, config.allow_fundamentals)`（沒有 `end`），`self.s = as_research_session(session)`。
- 採用邏輯（final 第 195–197 行）：`session = as_research_session(session)`；`self.readiness = check_readiness(session, config.allow_fundamentals, config.end)`；`self.s, self.strategy, self.cfg = session, strategy, config`。兩邊各自的新意都在：PIT 的「研究只拿 `ResearchSession`」與 PR #9 的「readiness 用回測結束日截止」。
- 可能丟失：PIT 那一行的 `check_readiness(session, allow_fundamentals)` 少了 `end`——這正是 PR #9 要修的行為，採用 PR #9 的版本。`as_research_session` 在 PIT 的版本裡被呼叫兩次，是冪等的，合併成一次。
- 測試：`test_reconciliation.py::test_ready_through_stops_before_the_first_problem_day`、`test_moving_the_check_forward_does_not_take_readiness_from_an_earlier_window`、`test_readiness_stays_fail_closed_past_the_checked_window`、`test_reconciliation_never_lets_data_in_before_it_was_known`（PR #9 的 readiness 截止）；`test_research_boundary.py::test_the_real_session_never_enters_research_code`、`test_a_strategy_finds_no_connection_raw_sql_or_unknown_dataset`（PIT 的邊界）；`test_research.py` 的回測測試（`READY` 含 `window`）。
- 為何不破壞 PR #9：`check_readiness` 的簽名與 `end` 參數沒有被碰，readiness 邏輯本身（`engine.py` 的 `check_readiness`，final 第 164 行起）與 PR #9 相同；`0005a` 的 migration 與 `reconcile.py` 只多了 `@audit_only` 裝飾器（見下）。

### 步驟 4：PR #8 併入（ours `60e73f4`，theirs `5c894ae`＝PR #8）
| # | 檔案 | base／ours／theirs → result＝final 的 blob |
|---|---|---|
| 3 | `CHANGELOG.md` | `6192548e0139`／`b086824aaf89`／`cf021b85a058` → `b1a71e0e50ac` |
| 4 | `TASKS.md` | `e6a6200dbb30`／`04d23997e807`／`d60ff720ea6c` → `7af3c6c68830` |
| 5 | `backend/aqt/cli.py` | `1ff3e17237f4`／`61d4238f3ae8`／`bcda2a77ce10` → `8f9a5a465bc1` |
| 6 | `backend/aqt/research/dataview.py` | `451b08b11537`／`4469330b10d1`／`6945318484de` → `6a12217b440f` |
| 7 | `backend/aqt/research/evaluation.py` | `abfd75d5882c`／`7ffc77192de2`／`687b7a0f1b1d` → `e122d01150a9` |
| 8 | `evidence/MIGRATION_PLAN_0004_0005.md` | `cbd07ba67732`（base）／`abfa16d8da28`／`98359c7a77e5` → `abfa16d8da28`（add/add：取 ours） |

**#3、#4 CHANGELOG.md、TASKS.md**：兩邊條目都保留（PR #8 的 `0.4.0` 在 CHANGELOG 第 77 行）；無程式，無丟失。

**#5 cli.py**（final 第 289–320 行附近）
- 衝突：PR #9 在 `elif` 鏈新增 `reconcile-job`（第 289 行），PR #8 在同一位置新增 `factor-study`（第 292 行）與 `research-registry`（第 316 行）。
- 採用邏輯：三個分支全部保留（ours 在前、theirs 在後）。PR #8 的 `factor-study`、`research-registry` 原本用 `get_engine()` 的 session；整合改為 `research_engine()`（第 267–268、299–300、317–319 行）——這是 PIT 對所有研究命令的既有規則（有 `AQT_RESEARCH_DATABASE_URL` 就用研究登入，沒有就使用應用程式登入並大聲警告）。
- 可能丟失／行為改變：
  1. 這兩個命令在設了 `AQT_RESEARCH_DATABASE_URL` 時改用研究登入；沒設時行為與原來相同，多一個警告。
  2. **（第五輪更新）** 先前這三個入口沒有任何直接測試；現在 `tests/test_integration_cli_entries.py`（整合專屬，7 項）用 `aqt.cli.main` 直接驅動：`factor-study`、`research-registry` 必須用 `research_engine()`、拿到 `ResearchSession`（purpose＝research），並拒絕受限三表、`raw_payloads`、`data_quality_issues`、未知資料表、原生 SQL 與帶有稽核結果的參數；`reconcile-job` 只能在研究之外以應用程式引擎執行，研究內被拒絕，輸出只有摘要。為了讓測試成立，整合修補 2 讓這兩個命令把 session 包成 `ResearchSession`（原本 `check_readiness`、`save_studies`、`registry_listing` 拿到的是原始 Session）。
  3. 研究角色提案現在對五張表完全沒有權限（見 `DB_SIDE_INTERFACE_PROPOSAL.md`）；角色尚未套用，用研究登入跑這兩個命令的路徑也沒有真實驗證。
- 為何不破壞：`reconcile-job` 的區塊與 PR #9 逐字相同；`require_schema`（PR #7）在 `main()` 開頭呼叫的程式不在衝突範圍；PR #8 的因子研究函式 `run_study` 本身沒變（只多 `@guarded`，見下）。

**#6 dataview.py `DataView.__init__`**（final 第 33–36 行）
- ours（PIT）：簽名沒有 `universe_cache`，`self._s = as_research_session(session)`。theirs（PR #8）：簽名多 `universe_cache: dict | None = None`，`self._s = session`。
- 採用邏輯：簽名取 PR #8 的（含 `universe_cache`），`self._s = as_research_session(session)`（PIT）。
- 可能丟失：PR #8 的程式若依賴 `view._s` 是真正的 `Session`（例如呼叫 `.query()`、`.bind`、`.commit()`），會壞。已檢查 `factors.py`、`regimes.py`、`registry.py`、`promotion.py`、`research_run.py`：沒有任何 `._s`、`.query(`、`get_bind`、`.bind`、`.commit(`、`.begin(`、`.connection(` 的使用。
- 測試：`test_research.py` 的因子與研究層測試（`test_factor_values_use_only_data_up_to_the_decision_day`、`test_study_runs_and_is_stored_append_only_with_holm_adjustment`、`test_study_dates_do_not_overlap_and_refuse_overlap`）；`test_research_boundary.py::test_the_real_session_never_enters_research_code`；整合專屬 `test_pr8_modules_import_and_do_not_mention_the_tables`。

**#7 evaluation.py**（final 第 89 行 `walk_forward_benchmark`、第 101–102 行 `@guarded` + `walk_forward`）
- 衝突：PIT 在 `walk_forward` 上有 `@guarded`；PR #8 在同一位置新增 `walk_forward_benchmark` 函式。
- 採用邏輯：保留新函式（第 89 行，沒有 `@guarded`，它只是被 `walk_forward` 內部呼叫的輔助），`@guarded` 留在 `walk_forward` 上（第 101 行）。`run_and_save`（第 36 行）、`out_of_sample`（第 60 行）的 `@guarded` 不在衝突內。
- 可能丟失：若 `@guarded` 被誤放在 `walk_forward_benchmark` 上，`walk_forward` 會失去守門（第一輪整合就發生過，已更正）。現在 `@guarded` 緊接在 `def walk_forward` 前一行。
- 測試：`test_research_boundary.py` 與 `test_observed_pit.py` 的 `test_evaluation_entries_refuse`、`test_every_entry_point_is_guarded`；`test_research.py::test_walk_forward_summary_needs_clean_window_runs`（PR #8 的基準曲線）。

**#8 evidence/MIGRATION_PLAN_0004_0005.md**
- 衝突：PR #7 與 PR #8 各自新增同名檔案（add/add）。PR #8 的版本是舊版（93 行，註明「0006 不在這次範圍」），PR #7 的版本是部署安全 PR 重寫後的版本（156 行，含 `migrate.ps1`、不可變映像標籤、回退政策、第 185 行說明 PR #9／#8 若核准，目標版本變成 `0005a`，`0006` 要改接在 `0005a` 之後）。
- 採用邏輯：取 ours（PR #7 的版本，blob `abfa16d8da28`）。
- 可能丟失：PR #8 舊版的措辭；其內容是 PR #7 版本的子集（兩者的演練數據同源）。
- 測試：無（文件）。
- 為何不破壞 PR #7：PR #7 的部署計畫完整保留。`git diff 972d9e7 4d11b6e --stat -- scripts` 沒有輸出（部署腳本逐位元不變）。

## 整合修補（commit `4d11b6e`）
補丁檔：`integration_pit2/integ_pit2_fixups.patch`，**SHA-256 `9c83bcc7a1a4663a0049cc57f932113641e9b4e2759c7c24b53f84de199a3324`**（檔案原樣）；去掉檔頭 BOM 並把 CRLF 正規化為 LF 後是 `32d956d4b6ee487512f2cfc14581669bc82381ddf0be6fae86b2a4d77392aade`，這也是從 git 重新執行 `git diff db3b1ef 4d11b6e` 得到的輸出的 SHA-256（獨立 verifier 重新產生並比對過）。每段 hunk 的雜湊是對該次 `git diff` 輸出中 hunk 文字（含 `@@` 行，LF）算的。行號是修補後（final）的行號。

| 檔案 | 函式／位置 | 行（final） | 變更 | hunk SHA-256（前 12 碼） |
|---|---|---|---|---|
| `backend/alembic/versions/0006_factor_studies.py` | 檔頭 docstring `Revises`、模組變數 `down_revision` | 4、11 | `0005` → `0005a`（避免和 `0005a` 形成兩個 head） | `148e538814a8` |
| `backend/aqt/data/reconcile.py` | 模組 import | 23 | 新增 `from aqt.capability import audit_only` | `be28caefac72` |
| 同上 | `verify_daily_job` | 127 | 加 `@audit_only` | `33926bc6a49a` |
| 同上 | `ledger_verify` | 204 | 加 `@audit_only` | `fc3e1531032e` |
| 同上 | `ledger_append` | 236 | 加 `@audit_only` | `6c94904f8e38` |
| `backend/aqt/table_audit.py` | 模組 import 與 `audit_tables` | 14、20 | 新增 import，`audit_tables` 加 `@audit_only` | `58a3e6515016` |
| `backend/aqt/research/factors.py` | 模組 import | 30 | 新增 `from aqt.capability import guarded` | `a53e9752f0ca` |
| 同上 | `run_study` | 192 | 加 `@guarded` | `fac89acd7a76` |
| `backend/tests/test_reconciliation.py` | `test_a_changed_row_makes_the_outcome_incomplete_and_does_not_clear_the_day` | 83 | SQL 子查詢改為 `min(security_id) … WHERE close IS NOT NULL`（原本假設最小的股票 id 一定有價格） | `28f73be4c242` |
| 同上 | `test_reconciliation_never_lets_data_in_before_it_was_known` | 374 | 同上，改用有價格的最小 id | `c31320db72d0` |
| `backend/tests/test_research.py` | `READY` 常數 | 32 | 加 `"window": "2019-01-01..2099-12-31"`（PR #9 的 readiness 要檢查窗口） | `dedec21f3abf` |
| `backend/tests/test_observed_pit.py` | 檔尾新增（`_stuck_job` 第 827 行起，`test_table_audit_entry_is_allowed_and_refused_in_research` 第 946 行） | 823–951 | 新增 126 行、18 項整合專屬測試；與第一輪整合的內容相同 | `efdad98f8d3d` |

**這些修補沒有改變任何 PR 的函式內容**：`reconcile.py`、`table_audit.py`、`factors.py` 只多裝飾器與 import（`git diff 85f9457 4d11b6e --numstat -- backend/aqt/data/reconcile.py` ＝ `4 0`）；`0005a_job_reconciliations.py` 與 PR #9 逐位元相同（`git diff` 無輸出）。

## 為何不會破壞三個 PR（證據與限制）
**PR #7 部署安全**
- `scripts/` 與 PR #7 逐位元相同；`Dockerfile` 同時有映像 digest 釘住（第 2 行）、`--require-hashes`（第 6 行）與 `ARG AQT_BUILD_COMMIT`／`LABEL …revision`（第 9–11 行）；PR #7 的 `test_schema_guard.py` 15 項在整合中全部通過。
- `schema_guard.py` 與 PR #7 的差異（兩行：`job_reconciliations` 納入「有稽核紀錄就不可降版」）是 PR #9 自己的 commit `4acadfe` 帶來的，不是整合造成的。
- 限制：沒有重跑 PR #7 的沙箱演練（`rehearsal2b`），因為禁止；所以「含防護的 main 映像在部署流程下可用」未驗證。

**PR #9 reconciliation**
- `0005a` migration 逐位元相同；`reconcile.py` 只多裝飾器；`reconcile.py` 的 27 項測試（`test_reconciliation.py`）在整合中全部通過。
- 限制：兩個測試資料修正（#硬寫最小 id）是整合修補，不在 PR #9 內；`@audit_only` 讓 `verify_daily_job` 在研究入口內被拒絕，這是新行為（有測試 `test_reconcile_audit_entry_is_allowed_and_refused_in_research` 等）。

**PR #8 研究層**
- 因子、制度、登錄、晉級模組沒有被修改（`git diff 5c894ae 4d11b6e --numstat -- backend/aqt/research` 只列出 `dataview.py`、`dry_run.py`、`engine.py`、`evaluation.py`、`factors.py`、`fingerprint.py`、`records.py`，其中 `factors.py` 只多 2 行）；PR #8 的 16 項測試在整合中通過。
- 限制：這兩個命令現在有直接入口測試（整合修補 2 之後）；用真實研究登入執行的路徑沒有驗證（角色未套用）。

## 步驟 5 與整合修補 2（第五輪新增；舊的 8 個衝突與 `4d11b6e` 的內容不變）
**步驟 5：併入更新後的 PIT（`79860d3`，含 `ops/research_role.sql` 重寫、`0005c` 提案、`test_research_role_sql.py`、`test_cli_entry_rules.py`）**
- ours `4d11b6e`，theirs `79860d3`，結果 `1456b7bcdb0efd64ab759efc164285b8d492c892`；衝突 1 個：
- **#9 `CHANGELOG.md`**：兩邊都在最上面新增條目 → 兩邊條目全部保留，只移除標記。無程式、無丟失。`TASKS.md` 與其他檔案自動合併，沒有衝突標記（由完整測試覆蓋，沒有逐檔人工複查）。完整差異：`integration_pit2/conflict_resolution_step5_PIT2.diff`。

**整合修補 2（commit `939c3be00561311f8fae489db8a13afad70ee93e`）**
補丁檔：`integration_pit2/integ_pit2_fixup2.patch`，SHA-256 `c607510b0351ef050691dede21ca4da06f4d1cc33dc063d989642d79aa13d6da`（等於從 git 重新執行 `git diff 1456b7b 939c3be` 的輸出）。hunk 雜湊同前述方法；行號是修補後的行號。

| 檔案 | 函式／位置 | 行（final） | 變更 | hunk SHA-256（前 12 碼） |
|---|---|---|---|---|
| `backend/aqt/cli.py` | `main()` 的 `factor-study` 分支 | 296–305（`as_research_session` 在 299、302） | `with session_scope(research_engine()) as raw:` ＋ `s = as_research_session(raw)`；`check_readiness`、`run_study`、`save_studies` 都用 `s` | `996bdb92747b` |
| 同上 | `main()` 的 `research-registry` 分支 | 316–326（319、323） | `registry_listing(as_research_session(raw))` | `7d5ad94299df` |
| `backend/tests/test_cli_entry_rules.py` | 模組常數 `AUDIT`、`OTHER` | 20–29 | 把 PR #7、#9 新增的指令分類：`AUDIT` 加 `reconcile-ledger-verify`、`table-audit`、`table-compare`；`OTHER` 加 `schema-status`、`rollback-check`（PIT 分支沒有這些指令，所以測試的分類表在整合裡要補） | `4526fb67460c` |
| `backend/tests/test_integration_cli_entries.py` | 新檔（7 項） | 1–220 | 直接入口測試；副本在 `integration_pit2/test_integration_cli_entries.py` | `d2ff2ce51c5b` |

- 可能丟失／行為改變：`factor-study`、`research-registry` 的 `check_readiness`、`save_studies`、`registry_listing` 現在經 `ResearchSession`（只有 execute／scalars／scalar／get／add／add_all／flush，限允許清單的表）；它們用到的只有 `execute`、`add`、`flush`（已讀碼並由 `test_factor_study_cli_saves_through_a_research_session_too` 與 `test_research_registry_cli_*` 實跑確認）。
- 變異檢查：把兩個命令改回原始 Session，測試各自失敗。

## 步驟 6 與整合修補 3（第六輪新增；前面的內容不變）
**步驟 6：併入更新後的 PIT（`9a086b3`，必填 cutoff 的修正與 22 項回歸測試）**
- ours `939c3be`，theirs `9a086b3`，結果 `8055ad6fee71383dc14a8e3c8e7054010f3e83ff`；衝突 1 個：
- **#10 `CHANGELOG.md`**：兩邊都在最上面新增條目 → 兩邊條目全部保留。無程式、無丟失。完整差異：`integration_pit2/conflict_resolution_step6_PIT3.diff`。

**整合修補 3（commit `847a4457798541acfa3126255f3ba088c805075a`）——一個語意衝突，不是文字衝突**
補丁檔：`integration_pit2/integ_pit2_fixup3.patch`，SHA-256 `69bebf2113958eec2bab41af83ecf6e76cf17313250933e53b44df4e4dca59d7`。
- **發現方式：** 隔離矩陣第一次跑整合時，PR #8 的 `tests/test_research.py::test_needs_rerun_and_revised_data_are_not_evidence` 在每個種子都失敗（1 failed、483 passed）。我在第二個種子失敗後自己停掉那一輪（輸出保留在 `seed_runs_v7/integ_attempt1_FAILED/`，沒有刪）。
- **原因：** PR #8 的晉級檢查 `evidence_problems` 把「資料指紋變了」當成「資料被修訂」。PIT 現在讓資料指紋在視窗最後一個決策時間截止，視窗結束後 30 天才發現的異常旗標不在該視窗的資料版本裡，所以指紋不再改變；該回測仍由 `NEEDS_RERUN` 擋住。PR #8 的那個測試同時斷言了 `NEEDS_RERUN` 與 `data changed`，後者不再成立。
- **處理：** 只改那一個斷言：保留 `NEEDS_RERUN`，並斷言**沒有**「data changed」（`tests/test_research.py` 第 `test_needs_rerun…` 函式，+4／−1 行）。同一個測試後半段（視窗內的 `daily_prices` 被修訂 → 仍然報 `data changed: daily_prices`）沒動，仍然通過。
- **可能丟失的行為：** 對「視窗結束後才發現的品質旗標」，PR #8 的晉級檢查不再同時給出「資料變了」這一條訊息；仍然被 `NEEDS_RERUN` 擋下。對視窗內的資料修訂，行為不變。
- **要審查者決定的：** 這是 PIT 的語意（較晚才知道的東西不可改變較早的資料版本）與 PR #8 原本的假設（指紋變了就代表證據過期）的取捨；我選擇前者，並把後者留在 `NEEDS_RERUN`。如果審查者認為 PR #8 需要保留「任何資料變動都使證據過期」，需要另外設計（例如把「已知於視窗結束後的旗標」另列），這一輪沒有做。

## 步驟 7、整合修補 4、步驟 8（第七輪新增；前面的內容不變）
**步驟 7：併入 PIT `28d7658`（marker 的資料日期範圍、研究登入模式、`_open_research_engine`、拋棄式 PostgreSQL 權限檢查）**
- ours `847a445`，theirs `28d7658`，結果 `c59d3ee208309cdb8fce33943e8415eb7cf416af`；衝突 2 個。完整差異：`integration_pit2/conflict_resolution_step7_PIT4.diff`。
- **#11 `CHANGELOG.md`**：兩邊條目全部保留。
- **#12 `backend/aqt/cli.py`**：PR #7 在 `main()` 前新增 `_require_schema_unless_offline`，PIT 在同一位置新增 `_open_research_engine`（研究指令的唯一引擎入口：印出保護標示、production-safe 模式下拒絕）。**兩個函式都保留**（HEAD 的在前、PIT 的在後）。可能丟失：無（兩者互不呼叫）。測試：PR #7 的 `test_schema_guard.py::test_commands_refuse_to_start_on_a_stale_schema`（15 項）、PIT 的 `test_research_login_modes.py`、整合 `test_integration_cli_entries.py`。

**整合修補 4（commit `067a3e6c11c4dc0c4489720be803c92226c9ba44`）**
補丁檔：`integration_pit2/integ_pit2_fixup4.patch`，SHA-256 `48da492175946c7c2053dbed8c7ac087482b151a9cacf4ac1be093f7de051a8f`（等於從 git 重新執行 `git diff c59d3ee 067a3e6` 的輸出）。
| 檔案 | 函式／位置 | 行（final `24b54d0`） | 變更 | hunk SHA-256（前 12 碼） |
|---|---|---|---|---|
| `backend/aqt/cli.py` | `main()` 的 `factor-study` 分支 | 312–319（`_open_research_engine` 在 316） | 引擎改用 `_open_research_engine()`（印保護標示、production-safe 模式拒絕），並 `from aqt.db import research_protection` | `53307c1ca839` |
| 同上 | `factor-study` 的輸出與 `research-registry` 分支 | 323–340（`out["protection"]` 在 326，報告檔路徑的輸出在 333，`research-registry` 在 337） | 兩種輸出形狀都加 `protection`；`research-registry` 的 stdout 維持純列表，標示只在 stderr | `16b99b353ee9` |
| `backend/tests/test_integration_cli_entries.py` | 檔尾新增（4 個測試函式，展開為 5 項） | 218–251 | 保護標示（stderr、JSON）與 production-safe 拒絕，`factor-study`、`research-registry` 各一 | `23949944f187` |
- 可能丟失／行為改變：`factor-study`、`research-registry` 現在每次執行都在 stderr 印一行 `RESEARCH PROTECTION: …`，`factor-study` 的 JSON 多一個 `protection` 欄位；`AQT_RESEARCH_REQUIRE_LOGIN=true` 時兩者直接拒絕。預設（旗標關）下行為不變，只多標示。
- 這修補存在的原因：PIT 的測試 `test_cli_entry_rules` 要求每個研究指令只用研究引擎入口；PR #8 的兩個指令原本直接呼叫 `research_engine()`，沒有標示也沒有拒絕模式，B 要求 CLI 層一律標示「僅應用層、C3 未成立」。

**步驟 8：併入 PIT `96f0c06`**（只改 `tests/test_research_login_modes.py`：在整合裡 `main()` 會先對應用程式引擎做 PR #7 的 schema 檢查，該測試沒有資料庫，所以在存在 `aqt.schema_guard` 時把檢查換成空函式）。結果 `24b54d0f6da029dad8a09c86d47005e64f4dd101`（整合 HEAD），**無衝突**（`git show --cc` 只有標頭）。

## 另外要讓審查者知道的事（與衝突無關，但同樣屬於整合的風險）
- **資料庫角色提案已改為對五張表完全沒有權限**，但這代表：套用該角色而沒有資料庫端窄介面，所有研究命令會 `permission denied`。所以 C3 現在不成立（`SOURCE_OF_TRUTH.md`、`DB_SIDE_INTERFACE_PROPOSAL.md`）。
- 自動合併（沒有衝突標記）的檔案也有可能改變語意；步驟 3、4 之間由 git 自動合併的程式檔列在 `git diff --name-only 85f9457 60e73f4 -- backend/aqt`。整體由完整測試覆蓋，沒有逐檔人工複查。
