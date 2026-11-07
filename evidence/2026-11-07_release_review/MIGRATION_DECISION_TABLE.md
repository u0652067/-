# Migration／部署決策表（2026-11-07）

**三種東西要分開看：**
- **可正式 migration**＝在某個 PR 的 Alembic 版本鏈（`backend/alembic/versions/`）內、有 revision/down_revision、經過審查；
- **整合測試 DDL**＝只存在於暫時整合樹的版本鏈或拋棄式測試資料庫的 DDL，**不是**任何 PR 的內容；
- **提案**＝`backend/alembic/proposed/` 或 `backend/ops/proposed_*.sql`，不在版本鏈，只在拋棄式資料庫或回滾交易內驗證過。
**拋棄式資料庫上的測試通過，不是對正式庫部署的證明。** 正式庫目前 schema 為 `0003`；以下全部**未授權**、現在**不可套用**。

| 項目 | 類別 | 在哪個版本鏈 | 已測試什麼 | 依賴的 PR／前置 | 已授權 | 現在可套用 |
|---|---|---|---|---|---|---|
| `0004_backtest_audit` | 可正式 migration | `origin/main` 的 `versions/`（所有單位共有） | 每個測試套件都在拋棄式 PostgreSQL 以 Alembic 建 schema；2026-11-05 沙箱演練（正式庫複本，`MIGRATION_PLAN_0004_0005.md` 第 3 節）；PR #7／#8／#9 本輪各自實跑通過 | PR #7（不可變映像、migration 只能手動）；備份與窗口 | **否** | **否** |
| `0005_quality_effective_at` | 可正式 migration | 同上 | 同上 | 同 0004，且接在 0004 後 | **否** | **否** |
| `0005a_job_reconciliations` | 可正式 migration（在 PR #9 的鏈上，`down_revision=0005`） | PR #9 `versions/` | PR #9 本輪實跑 165 passed；整合樹 608×5；觸發器（UPDATE/DELETE/TRUNCATE 被拒絕）有直接測試 | PR #7、PR #9；0004、0005 先套用 | **否** | **否** |
| `0005b_institutional_observations` | **提案** | 僅在 PIT 分支 `backend/alembic/proposed/`，**不在**版本鏈 | PIT 測試與 `ops/privilege_check.py` 在拋棄式庫以實連驗證（43 項；不證明 C3） | 需先決定資料庫角色（C3）與 PIT 採用 | **否** | **否** |
| `0005c_research_api` | **提案** | 同上 | 同上；缺 cutoff 即 RAISE 的提案函式有測試 | 同上 | **否** | **否** |
| `0006_factor_studies` | 可正式 migration（PR #8 鏈上，`down_revision=0005`）；**整合樹把它改接 `0005a`＝整合測試 DDL，不是 PR 內容** | PR #8 `versions/`（單獨）；整合樹 `versions/`（0005a→0006） | PR #8 本輪實跑 154 passed；整合樹 608×5 | PR #8；若與 PR #9 同時採用，必須先決定鏈的順序（目前兩個 PR 的鏈衝突） | **否** | **否** |
| `job_runs` 鎖定提案（`ops/proposed_job_runs_lock.sql`） | **提案** | 不在任何版本鏈 | 回滾交易內驗證：正常生命週期允許、其餘 9 種被拒絕、提交後無新物件 | 需另寫成 Alembic revision；備份、窗口；注意表擁有者可停用觸發器 | **否** | **否** |
| `job_run_events` 事件帳本提案（`ops/proposed_job_run_events.sql`） | **提案** | 不在任何版本鏈 | 回滾交易內驗證：START/FINISH 雜湊鏈在資料庫外重算相符、事件 UPDATE/DELETE/TRUNCATE 被拒絕 | 同上，且需在鎖定提案之後 | **否** | **否** |
| 整合樹的完整鏈（0001…0005、0005a、0006） | **整合測試 DDL** | 只在 `tmp/integ-pit2` | 608×5 | 整合補丁尚不是 PR commit | **否** | **否** |

## 套用順序的建議（僅供決策，不是授權）
`PR #7（G1）` → `0004`、`0005`（G6）→ `PR #9 ＋ 整合補丁（G2／G5）` → `0005a`（G7）→ 決定 `0006` 鏈 → `PR #8`（G3）→ `0006`（G8）→ job 2065（G9）。PIT（G4）與資料庫提案（G10、G11）可在之後另外排。
每一步都需要：核准、備份並還原驗證、前後全表稽核、避開 07:40／17:45／19:30／22:15 的窗口、回退計畫（`MIGRATION_PLAN_0004_0005.md` 第 6 節：寫入任何稽核紀錄後唯一標準回復是從備份還原）。
