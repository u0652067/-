# 新的暫時整合：PR #7 → PR #9 → PIT → PR #8（第五輪更新：再併入更新後的 PIT，加整合修補 2）

**這是暫時驗證，不是合併。** 沒有推送、沒有合併任何 PR、沒有 migration、沒有碰正式資料庫或容器。舊的 `E:/aqt-integ`（`tmp/integ-all`，HEAD `d602d11`，10 個未提交修改）完全沒動。

> 8 個手動衝突（步驟 3、4）加上第五輪的 1 個（步驟 5）、以及整合修補每一段的審查（三方 blob、採用邏輯、可能丟失的行為、對應測試、檔案／函式／行號）見 `INTEGRATION_CONFLICT_REVIEW.md`。

## 工作樹
| 項目 | 值 |
|---|---|
| 路徑／分支 | `E:/aqt-integ-pit2`／`tmp/integ-pit2`（只在本機） |
| 起點 | `origin/main` `cbd07ba6773285cfe12cc49aa014f157542da988` |
| 測試用 `.env` | 由 `.env.example` 複製（未提交、被 `.gitignore` 忽略）；測試資料庫密碼是用完即丟的 `throwaway-test-only`，不是任何真實密碼 |
| 上一輪的終點 | tag `tmp-pit2-round3-4d11b6e`（`4d11b6e`，PIT `b2f7b91`，436 passed）：第四輪審查用的版本，保留在歷史中 |
| 第一輪（已被取代） | tag `tmp-pit2-first-pass-ec1e43a`：用 PIT `ec1e43a` 整合，只跑了未設定 seed：430 passed。之後 PIT 又加了防回歸測試與 `RESEARCH_FORBIDDEN_TABLES`，所以整個重做；下面是最終版 |

## commit 順序（`merge_log.txt`）
| 步驟 | 動作 | 基準 commit | 結果 commit | 手動衝突 |
|---|---|---|---|---|
| 1 | 併入 PR #7（`claude/deploy-safety`，本機） | main `cbd07ba` | `972d9e7c745bee4254f2dbeb4dc7407963b55e93`（fast-forward） | 無 |
| 2 | 併入 PR #9（`claude/job-reconciliation`，本機，包含 PR #7） | `972d9e7` | `85f9457ca8d104e027160b640c58270a36bbd6fa`（fast-forward） | 無 |
| 3 | 併入 PIT `b2f7b9168fc287402412c6e24f8d2e3680d3632e` | `85f9457` | `60e73f4ba243a8bbcfb223590fb7c81cc071d1af`（merge） | 2 個，見下 |
| 4 | 併入 PR #8（`claude/phase2-research`） | `60e73f4`；PR #8 `5c894ae386aea8cd6c9e5cfb64c49541dea1e928` | `db3b1ef9f29a935056cb8870a806cc00ae0147e5`（merge） | 6 個，見下 |
| 5 | 整合修補（一個 commit） | `db3b1ef` | `4d11b6e6fd1818156fef1532ec6b3166dada0387` | — |
| 6 | **（第五輪）** 併入更新後的 PIT `79860d30ba652b084664356ab4d20c19b663afcb` | `4d11b6e` | `1456b7bcdb0efd64ab759efc164285b8d492c892`（merge） | 1 個（`CHANGELOG.md`，兩邊保留） |
| 7 | **（第五輪）** 整合修補 2：`factor-study`／`research-registry` 包 `ResearchSession`、CLI 分類表補 PR #7／#9 指令、整合專屬 CLI 入口測試 7 項 | `1456b7b` | `939c3be00561311f8fae489db8a13afad70ee93e` | — |
| 8 | **（第六輪）** 併入更新後的 PIT `9a086b3f7e45cd3ebece6a193bc815dfa4b05ccf`（必填 cutoff） | `939c3be` | `8055ad6fee71383dc14a8e3c8e7054010f3e83ff`（merge） | 1 個（`CHANGELOG.md`，兩邊保留） |
| 9 | **（第六輪）** 整合修補 3：PR #8 的一個測試斷言配合 PIT 的 cut-off 語意（見衝突審查） | `8055ad6` | `847a4457798541acfa3126255f3ba088c805075a` | — |
| 10 | **（第七輪）** 併入更新後的 PIT `28d765893d622bfbcc97dc235de36838dc72fed4`（marker 的資料日期範圍、研究登入模式、權限檢查） | `847a445` | `c59d3ee208309cdb8fce33943e8415eb7cf416af`（merge） | 2 個（`CHANGELOG.md`；`cli.py`：PR #7 的 `_require_schema_unless_offline` 與 PIT 的 `_open_research_engine` 兩個函式都保留） |
| 11 | **（第七輪）** 整合修補 4：`factor-study`、`research-registry` 用同一個引擎入口與標示，直接 CLI 測試 | `c59d3ee` | `067a3e6c11c4dc0c4489720be803c92226c9ba44` | — |
| 12 | **（第七輪）** 併入 PIT `96f0c066c60bb4619558301307798610de54cfef`（只改一個測試檔，讓登入模式測試在整合裡也能跑） | `067a3e6` | `24b54d0f6da029dad8a09c86d47005e64f4dd101`（merge，整合 HEAD） | 無 |

本機的 PR #7、#9 比 GitHub 新（只多文件），因為禁止推送；整合用本機版本。

## 手動衝突與處理（完整差異在 `conflict_resolution_step3_PIT.diff`、`conflict_resolution_step4_PR8.diff`）
**步驟 3（PIT）**
| 檔案 | 衝突 | 處理 |
|---|---|---|
| `CHANGELOG.md` | 兩邊都在最上面加條目 | 兩邊都保留 |
| `backend/aqt/research/engine.py` | `Backtester.__init__`：PR #9 加了 `check_readiness(..., config.end)`，PIT 把 session 換成 `ResearchSession` | 兩者都要：先 `as_research_session(session)`，再 `check_readiness(session, ..., config.end)` |

**步驟 4（PR #8）**
| 檔案 | 衝突 | 處理 |
|---|---|---|
| `CHANGELOG.md`、`TASKS.md` | 條目 | 兩邊都保留 |
| `backend/aqt/cli.py` | PR #9 的 `reconcile-job` 與 PR #8 的 `factor-study`、`research-registry` 在同一位置 | 全部保留；`factor-study`、`research-registry` 改用 `research_engine()`（和 PIT 的其他研究命令一致） |
| `backend/aqt/research/dataview.py` | 建構子簽名（PR #8 加 `universe_cache`）與 PIT 的 `ResearchSession` 換手 | 簽名取 PR #8 的，`self._s = as_research_session(session)` |
| `backend/aqt/research/evaluation.py` | PR #8 新增 `walk_forward_benchmark`，PIT 在 `walk_forward` 上有 `@guarded` | 保留新函式，`@guarded` 留在 `walk_forward` |
| `evidence/MIGRATION_PLAN_0004_0005.md` | PR #7 與 PR #8 各自新增（add/add） | 保留 PR #7 的（部署計畫的正式版） |

**自動聯集合併不可用**：前一輪就曾把這些檔案弄壞，這次全部手動。

## 整合修補（`integ_pit2_fixups.patch`，SHA-256 `9c83bcc7a1a4663a0049cc57f932113641e9b4e2759c7c24b53f84de199a3324`）
10 個檔案之外沒有其他；沒有修改任何 PR 分支本身。
- `0006_factor_studies.py`：`down_revision` 改 `0005a`（否則和 `0005a` 形成兩個 head）。
- `reconcile.py`（PR #9）、`table_audit.py`（PR #7）：三個／一個函式加 `@audit_only`。
- `factors.run_study`（PR #8）：加 `@guarded`。
- `test_reconciliation.py` 兩處、`test_research.py` 一處：測試資料修正（硬寫「最小的股票 id 一定有價格」、缺 `window`），斷言不變。
- `test_observed_pit.py`：附加整合專屬測試 18 項（audit 服務在研究內被拒、審計結果不能進研究入口、因子研究入口被守門、PR #8 模組不碰受限表、table audit 入口）。內容與第一輪相同。

## 測試矩陣（完整未截斷輸出：`seed_runs_v8/`；先前輪次的矩陣與失敗／中斷證據：`30_previous_rounds/`；隔離證據：`isolation/`）
五個種子（未設定、0、1、15、39）。**每一次執行都有自己的 compose 專案與自己的測試資料庫容器**（`aqtiso-<目標>-<種子>`，用 `-p` 覆蓋檔案裡的 `name: aqt`），PIT 與整合並行也不共用任何東西；跑完用該專案的 `down` 移除，專案內剩下 0 個容器（日誌逐次記錄）。這一輪五次都完整完成，沒有中斷或失敗。
| 目標 | 結果 |
|---|---|
| PIT `96f0c06` | 五次都是 **438 passed**，0 failed，0 skip |
| 整合 `24b54d0`（`E:/aqt-integ-pit2`） | 五次都是 **525 passed**，0 failed，0 skip |

測試名單比較（`test_list_comparison.txt`）：五個 PIT 輸出名單相同，五個整合輸出名單相同；PIT 有整合沒有：**0**；整合多 **87** 項（PR #7 15、PR #8 16、PR #9 27、整合專屬 18、整合 CLI 入口 11）。438 ＋ 87 ＝ 525。

先前輪次的兩件事仍然有效且保留：第六輪第一次整合矩陣失敗（`integ_attempt1_FAILED/`）與第二次被中斷後補跑（日誌中的 `INTERRUPTED`），以及更早的共用測試資料庫 deadlock 事故（`isolation/INCIDENT_SHARED_TESTDB_DEADLOCK.md`）。

## 這個驗證沒有證明的
- 沒有執行 `rehearsal2b`、no-cache main 映像重建或任何部署（被禁止）。
- 沒有用真實的研究資料庫登入跑任何東西（角色未套用）。
- 沒有重新建置映像做 `--no-cache` 的 `pip freeze` 比對（鎖定檔與 Dockerfile 在整合裡沒有改，`test_lockfile_matches_the_environment_the_tests_run_in` 通過）。
- 沒有在整合版上重跑 PR #7 的沙箱升降級演練（`rehearsal2b`）；那需要含防護的 main 映像，是 `PIT_INTEGRATION_PLAN.md` 步驟 3 與 5 的事。
- 沒有另外演練 `0006` 的升級與降級；只有測試環境每次用 `alembic upgrade head` 建立資料庫成功（若有兩個 head 會失敗）。
- 整合修補尚未成為任何 PR 的 commit。
