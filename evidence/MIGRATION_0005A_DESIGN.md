# Migration 0005a（job_reconciliations）設計與影響分析

狀態：**只供審查，未套用，未授權。** 只在拋棄式測試資料庫與沙箱複本執行過。正式資料庫是 0003，這張表不存在。

## 為什麼需要
程序被砍的工作會永遠停在 RUNNING。`job_runs` 是歷史紀錄，不應改寫；但現有資料表沒有一張是「只能新增」且適合保存對帳結果的（`system_logs`、`notifications` 都沒有觸發器保護）。

## Schema
| 欄位 | 型別 | 限制 | 用途 |
|---|---|---|---|
| `id` | bigint | PK | 不可變識別 |
| `job_run_id` | bigint | NOT NULL，FK `job_runs.id` | 對應的工作 |
| `outcome` | varchar(24) | NOT NULL，CHECK `DATA_COMPLETE`／`DATA_INCOMPLETE` | 查核結果 |
| `reason` | text | NOT NULL | 原因 |
| `method` | text | NOT NULL | 查核方法全文 |
| `method_version` | varchar(32) | NOT NULL | 方法版本 |
| `verified_at` | timestamptz | NOT NULL | 查核時間 |
| `evidence` | jsonb | NOT NULL | 完整證據（不含逐列清單，含其 `rows_sha256`） |
| `evidence_sha256` | varchar(64) | NOT NULL | 證據雜湊 |
| `executed_by` | varchar(128) | NOT NULL | 操作者 |
| `reconciled_at` | timestamptz | NOT NULL，預設 now() | 寫入時間 |

索引：`ix_job_reconciliations_job (job_run_id)`。

## 唯一性與不可修改
- **唯一：** `UNIQUE (job_run_id, evidence_sha256)`，同一份證據不能重複記錄。
- **同一工作可有多筆：** 不設 `UNIQUE (job_run_id)`。結論要修正時只能新增一筆，舊紀錄保留，`integrity-check` 取該工作最新一筆。
- **不可修改：** `BEFORE UPDATE OR DELETE` 與 `BEFORE TRUNCATE` 觸發器，沿用既有 `aqt_forbid_change()`。
- **`job_runs` 不動：** migration 與程式都不寫這張表的既有列。
- **限制：** 有資料庫超級使用者權限的人可以停用觸發器，這和其他稽核表相同。

## 對 readiness 的影響
`integrity-check` 只在下列條件全部成立時，才把該日視為已對帳：
1. 該日最新一筆工作是 RUNNING。
2. 這筆工作的最新 reconciliation 是 `DATA_COMPLETE`。

同一天若又出現新的殘留工作，新工作沒有紀錄，仍是缺口。`FAILED`、`PARTIAL` 不能用 reconciliation 放行，要重跑。檔案 ledger 不參與判斷。

## 影響分析
| 項目 | 影響 |
|---|---|
| 既有資料 | 無。只新增一張空表、索引、兩個觸發器 |
| 執行時間 | 預期 1 秒內，沙箱 0003→0005a 全程數秒 |
| 鎖 | 建 FK 時短暫鎖 `job_runs`。migration 流程本來就先停 api、scheduler |
| 映像 | 含 0005a 的映像 head 是 `0005a`；`schema_guard` 會拒絕在 0005 上啟動 |
| 觸發器總數 | 28 → 30 |
| `rollback-check` | 納入 `job_reconciliations`，有紀錄就不允許 downgrade |
| `table-audit` | 自動涵蓋 |
| PR #8 | `0006` 的 `down_revision` 要由 `0005` 改成 `0005a`，否則 alembic 出現兩個 head |

## 升級
併入同一次核准的 migration，不單獨做：
1. 依 `MIGRATION_PLAN_0004_0005.md` 第 4 節，目標版本由 `0005` 改成 `0005a`。
2. 驗證：`alembic_version=0005a`；既有資料表全部相同；新表為 `backtest_run_invalidations`、`job_reconciliations`；觸發器 30 個。
3. `reconcile-job --job-id 2065 --record --reason ... --by ...`，寫入時重新查核。
4. `integrity-check --end <最近交易日>`，確認 `reconciled_days` 含 2026-11-02。

## 還原
- **尚未寫入任何 reconciliation：** 可經 `migrate.ps1 -DowngradeTo` 降版；`job_reconciliations` 是空的，沒有資料損失。
- **已寫入：** 不可 downgrade，`rollback-check` 會拒絕，唯一標準回復是從 pre-migration 備份還原。還原後 reconciliation 消失，要等再次升級後重新寫入。檔案 ledger 與證據檔保留在 git，不受還原影響。

## 沙箱證據
`evidence/2026-11-05_job_2065_reconciliation/sandbox_reconcile_log.txt`，以 commit `35efebe` 的映像在完整複本執行。
