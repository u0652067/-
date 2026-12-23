# PIT 安全整合計畫（PR #7 → PR #9 → PIT → PR #8）

**這是計畫，不是授權。** 這份文件不合併任何分支、不推送、不套用 migration、不部署、不重啟服務。每個標「需要你核准」的步驟，沒有你在討論串裡的明確同意就不會做。

> **2026-11-07 更新：**狀態是「PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護；研究 CLI 在未設定研究登入時僅有應用層（C3 未成立）」。本計畫的所有步驟都以「PIT 通過再審」為前提，**目前不滿足**。
> - PIT 程式 commit 現在是 `b2f7b91`（`ec1e43a` 之後又加了禁止表集合優先、內容雜湊檢查與防回歸測試）。下表中 PIT 的 commit 與測試數是**舊版**；最新結果見 `INTEGRATION_PIT2.md`。
> - **整合已在新的暫時工作樹 `E:/aqt-integ-pit2` 依本計畫順序（PR #7 → PR #9 → PIT → PR #8）重做並測試**：PIT 360 passed、整合 436 passed，各以未設定／0／1／15／39 五個獨立程序執行。基準 commit、手動衝突、補丁 SHA-256 與測試名單比較都在 `INTEGRATION_PIT2.md`。舊的 `E:/aqt-integ`（401 項，舊 PIT）仍保留，不適用於新版。
> - 這只是本機暫時驗證，**不是合併或部署的授權**；整合修補尚未成為任何 PR 的 commit，下面各步驟仍須使用者逐項核准。
> - 步驟 3（合併 PIT）的驗收新增：`tests/test_pit_provenance.py`（35 項）與 `ResearchSession` 公開方法清單測試必須通過；獨立 runner 設計（`THREAT_MODEL_AND_BOUNDARY.md`）若審查者要求實作，須先於步驟 3。

## 目前狀態（2026-11-06 22:20；PIT 一列為舊版，見上）
| 項目 | 狀態 |
|---|---|
| main | `cbd07ba`（含 migration 0004、0005 的檔案，**正式庫沒有套用**） |
| PR #7 `claude/deploy-safety` | GitHub `7c1a2db`；本機 `972d9e7`（比 GitHub 新，只有文件）。153 項測試 |
| PR #9 `claude/job-reconciliation`（基於 PR #7） | GitHub `c5045f6`；本機 `85f9457`。180 項測試。含 migration **0005a** |
| PR #8 `claude/phase2-research` | `5c894ae`。154 項測試。含 migration **0006**（目前接在 0005 後面） |
| PIT `claude/pit-institutional`（基於 main，**只在本機**） | `678b280`（程式 `34e6721`）。325 項測試。**沒有 migration** |
| 暫時整合（PIT + PR #7 + PR #9 + PR #8） | 401 項測試，五組 seed 一致；已不推送，補丁在 `integration_fixes.patch` |
| 正式資料庫 | 0003；api、scheduler 容器仍是舊映像，2026-11-05 重開機後由 Docker 自動啟動，沒有重建 |
| `.env` 的 `AQT_IMAGE` | `aqt-backend:main-7a89d6da132b`（0003 的回復映像） |

## 為什麼這個順序
1. **PR #7 先**：它提供「migration 不自動執行、映像不可變、備份驗證全部資料表、`migrate.ps1`」。之後任何一步動到 schema 都靠它把關。它沒有新 migration。
2. **PR #9 第二**：基於 PR #7，補上殘留工作的對帳與 readiness 的截止日邏輯，帶 migration `0005a`。沒有它，11-02 之後的日期在正式庫不能用於回測。
3. **PIT 第三**：它改了 `dataview`、`engine`、`universe`、`observed`、`fingerprint`、Dockerfile、鎖定檔；要建立在 PR #7（Dockerfile 的 commit 標籤）與 PR #9（readiness）之上，才能一次解掉衝突。它的 `@audit_only` 要套用到 PR #9 的 `reconcile` 與 PR #7 的 `table_audit`，所以必須在它們之後。
4. **PR #8 最後**：它帶 `0006`，要改接在 `0005a` 之後；它的 `factors.run_study` 要成為受控的研究入口；它的測試資料要補 `window`。

## 已知衝突與必要的修正（來自暫時整合，不是推測）
| 位置 | 衝突或問題 | 處理 |
|---|---|---|
| `CHANGELOG.md`、`TASKS.md`、`MIGRATION_PLAN_0004_0005.md` | 每個 PR 都改 | 手動合併，保留所有條目 |
| `engine.py`（PIT × PR #9） | readiness 的 `end` 參數 vs `ResearchSession` 換手 | 兩邊都要：先 `as_research_session`，再 `check_readiness(session, …, config.end)` |
| `dataview.py`、`cli.py`、`evaluation.py`、`engine.py`（PIT × PR #8） | 建構子簽名、`registry_listing` 縮排、`@guarded` 位置 | 逐一手動處理。**自動聯集合併會把這些弄壞**（暫時整合第一次就發生） |
| `reconcile.py`（PR #9）、`table_audit.py`（PR #7） | 會讀受限資料表 | 加 `@audit_only` |
| `factors.run_study`（PR #8） | 要是研究入口 | 加 `@guarded` |
| `0006_factor_studies.py`（PR #8） | 與 `0005a` 形成兩個 head | `down_revision = "0005a"` |
| PR #9 兩個測試、PR #8 `READY` | 硬寫股票 id／缺 `window` | 測試資料修正，斷言不變 |
| `Dockerfile`（PR #7 × PIT） | 沒有實際衝突 | 確認合併後同時有 `ARG AQT_BUILD_COMMIT` 與 `--require-hashes` |

真正整合時，這些修正要變成**看得到的 commit**，不是藏在合併裡。

## 步驟
每一步都要：完整測試（含未設定／0／1／15／39 五個 seed）全部通過，才進下一步。任何一步失敗：停下，不往後做，用該步的回退方式，回報給你。

### 步驟 0：你的決定（我不做）
- 審查 PR #7、PR #9、PIT。
- 決定是否納入 `0005a`（PR #9）。
- 決定是否要資料庫研究角色（步驟 7）。
- 決定是否推送本機分支，以及是否合併。

### 步驟 1：合併 PR #7 → main　【需要你核准合併】
- 內容：部署安全（無 migration）。
- 驗收：測試 153 通過；用合併後的 main commit 執行 `build-release.ps1`；在**沙箱**（獨立 compose 專案）重跑 `rehearsal2b.sh`，這次用合併後 main 的映像做全部步驟（先前是拆成兩個映像驗證的）。
- 備份：不需要（沒有碰正式庫）。沙箱用的備份：現有 `aqt_20261105_002745_pre_rehearsal2.dump`（已是兩天前），或需要新的時候由你決定是否對正式庫做一次唯讀 `pg_dump`（約 7 分鐘，會佔用正式庫 I/O）。
- Migration：無。
- 回退：GitHub 上 revert 合併 commit；正式環境本來就沒動。

### 步驟 2：PR #9 改接 main 並合併　【需要你核准合併】
- 內容：`0005a`、`reconcile`、readiness 截止日。
- 驗收：測試 180（+ main 138 的部分）通過；沙箱把完整複本升級 0003→0005a，跑 `table-audit` 前後比對（所有既有資料表相同）、`reconcile-job --job-id 2065`（唯讀，已驗證）、`integrity-check` 到最新交易日；沙箱內寫入 reconciliation 事件並確認 readiness 變化（已演練過）。
- 備份：沙箱用上述 dump。
- Migration：**`0005a` 進入程式碼，不進入正式庫**。正式庫仍是 0003。
- 回退：revert PR；沙箱丟棄。

### 步驟 3：PIT 合併 → main　【需要你核准推送與合併】
- 先把 PIT 重新基於步驟 2 後的 main，把上表的修正做成獨立 commit。
- 驗收：全部測試 + 五個 seed；重新建置映像（`--no-cache`、`--require-hashes`）並確認 `pip freeze` 與鎖定檔相同、改錯雜湊時建置失敗；`build-release.ps1` 產生含防護的 `main-<commit>` 映像；沙箱重跑 `rehearsal2b.sh`（這是先前一直列為「尚未驗證」的項目：含防護的 main 映像）。
- 備份：同上。
- Migration：無。
- 回退：revert PR；映像不可變，舊標籤還在。

### 步驟 4：PR #8（含 `0006`）→ main　【需要你核准合併】
- 內容：研究層；`down_revision` 改 `0005a`；`factors.run_study` 加守門。
- 驗收：測試通過；沙箱 0003→0005a→0006 升級、降回 0005a（無紀錄時）、再升級；候選策略登錄計畫在暫存複本重跑，結果與 `evidence/2026-11-05_phase2_research/` 一致（資料版本雜湊不同是預期的，因為資料窗變長）。
- Migration：`0006` 進入程式碼，不進入正式庫。
- 回退：revert PR。

### 步驟 5：最終映像與完整沙箱演練　（我做，不需要核准，不碰正式環境）
- 在最終 main commit 建 `main-<commit>` 映像；在沙箱做完整流程：還原、版本不符時 `start.ps1`／`restore.ps1`／`compose up` 都拒絕、升級、API／scheduler／補抓、寫入回測、downgrade 被拒絕、從備份還原。
- 產出：新的演練紀錄、更新後的 `MIGRATION_PLAN_0004_0005.md`（目標版本改成實際要套用的 head）。

### 步驟 6：正式庫 migration　【需要你另外核准：日期、時間窗、目標版本】
- 前提：步驟 1～5 完成，演練全部通過。
- 流程（沿用 `MIGRATION_PLAN_0004_0005.md` 第 4 節，目標版本依你的決定是 `0005`、`0005a` 或 `0006`）：避開 17:45、19:30、22:15、07:40 → 停 api、scheduler → `backup.ps1 -Verify`（全部資料表筆數相同）→ `table-audit` 升級前 → `.env` 改新映像 → `migrate.ps1 -Backup … -IHaveApproval` → `table-compare` → `integrity-check` → 寫入 job 2065 的 reconciliation 事件 → `start.ps1`。
- 備份：**必須**，且在服務停止後做、通過驗證。
- 回退：還沒有任何正式回測／稽核紀錄時，`migrate.ps1 -DowngradeTo`；寫入之後，只能從備份還原並改回 `aqt-backend:main-7a89d6da132b`。`0005a` 寫入 reconciliation 事件之後即不可 downgrade。

### 步驟 7：資料庫研究角色與資料庫端窄介面　【需要你核准，且需要有資料庫管理權限的人】
- 內容：`backend/ops/research_role.sql`（對五張表完全沒有權限）＋ `backend/alembic/proposed/0005c_research_api.py`（`research_api` 函式，只有提案）＋ `AQT_RESEARCH_DATABASE_URL`。設計與代價見 `DB_SIDE_INTERFACE_PROPOSAL.md`。
- **順序不能顛倒**：只套用角色會讓所有回測、評估、因子研究 `permission denied`。要先審查並在沙箱建立函式、把應用程式的 `observed_payloads`／`quality_view`／`raw_payload_marker` 改為呼叫它們（目前沒有這個程式碼），才能套用角色。**研究命令要在只有研究登入、沒有應用程式登入的環境執行**，否則角色形同虛設。
- 驗收：在拋棄式資料庫建立擁有者角色、角色與函式，用研究登入跑回測與因子研究，並證明直接讀五張表被資料庫拒絕、函式只回傳白名單內容。其中「以 `aqt_research` 連線的權限語意」已有拋棄式 PostgreSQL 的證據（`backend/ops/privilege_check.py`，`isolation/privilege_check_output.txt`）；**還沒有**的是：應用程式改為呼叫函式，並用研究登入跑完整回測與因子研究。
- 備份：不改資料，但仍建議有一份驗證過的備份。
- 回退：`DROP SCHEMA research_api CASCADE`、`DROP OWNED BY aqt_research; DROP ROLE aqt_research;`，取消環境變數。

### 步驟 8：版本化法人資料（選擇性）　【需要你決定，另案計畫】
- `0005b_institutional_observations`（提案，在 `alembic/proposed/`）、寫入端改寫、從 `raw_payloads` 回填。歷史修訂時間無法取得，所以不會讓 2026-11-01 以前的資料可用。

## 不做的事
- 不在沒有核准時合併、推送、套用 migration、建立資料庫角色、重建或重啟正式 api／scheduler。
- 不用自動聯集合併處理程式碼衝突。
- 不因為沙箱通過就跳過步驟 6 的獨立核准。

## 整合前仍需你核准的事項（彙總）
1. 推送本機分支（PR #7、#9 的本機 commit，以及 PIT）。
2. 逐一合併 PR #7、#9、PIT、#8。
3. `0005a` 是否納入。
4. 沙箱用備份：沿用舊的，或對正式庫再做一次唯讀 `pg_dump`。
5. 正式庫 migration 的日期、時間窗與目標版本。
6. 資料庫研究角色與獨立的研究環境。
7. 是否做 `0005b`。
