# TASKS（進度追蹤 — 每次收工更新）

最後更新：2026-12-25｜目前階段：**PHASE 2 已收尾（PR #7、#9、#8 合併進 main）；PHASE 3 模擬交易引擎開始**｜測試：233 passed（main）
自動接續記事本：專案資料夾 `autopilot/記事本.md`（Claude 每 30 分鐘讀取並接續）。
決策授權：2026-12-24 使用者表示 Claude 可自行採用建議的選項，不必每項等待回覆。正式資料庫寫入與 migration 仍先在記事本說明再做。

## ▶ 下一步
1. [x] 合併 PR #7（部署安全）→ #9（中斷工作對帳）→ #8（研究層），migration 鏈 `0005 → 0005a → 0006`，單一 head。
2. [x] （12/24 22:48 已在使用者電腦完成，備份 `backups\aqt_20261224_222308_pre_0006.dump`）正式資料庫套用 0004 → 0005 → 0005a → 0006（需在使用者電腦上操作 Docker；先備份、避開 07:40／17:45／19:30／22:15）。**套用前，新 main 映像會因 schema 版本不符拒絕啟動；正在跑的舊容器不受影響。**
3. [ ] 用正式庫暫存複本重跑 `research_run`，產生權益曲線／逐筆交易證據（PR #8 新增的匯出）。
4. [ ] 法人防護分支 `claude/pit-institutional`（本機，未推送）整理成 PR；PHASE 3 不讀法人資料，不阻擋。
5. [~] PHASE 3-1 風控與設定 ✅；3-2 委託成交 ✅（`aqt/sim/orders.py`）；3-3 現金帳／T+2／持倉 ✅（`aqt/sim/ledger.py`）；3-4 每日流程與排程 ✅（`daily.py`、`jobs.py`，18:30）；3-5 績效與唯讀 API ✅；3-6 與回測一致性 ✅。**待做：正式環境部署（套用 migration、建新映像、開帳戶），需要使用者電腦。**PHASE 3（設計：`autopilot/PHASE3_design.md`）：風控 → 委託成交 → 現金帳/T+2/持倉 → 每日排程 → 績效/API → 與回測一致性測試。
   策略決定（Claude 依建議採用）：正式模擬帳戶只交易晉級到 `WF_REVIEWED` 以上的策略，沒有就每日記錄觀望；另開「機制測試帳戶」跑基準策略，標記不是策略證據。

6. [x] PHASE 4（設計：`autopilot/PHASE4_design.md`，驗收：`autopilot/PHASE4_acceptance_report.md`）：4-1 市場環境＋技術評分（`aqt/scan/`，18:10）；4-2 分數驗證（`score_tech_v1` 進因子研究）；4-3 評分策略 `score_rank_v1`（候選，需晉級）；4-4 Claude 每日決策摘要（`aqt/ai/summary.py`，每日預算、`llm_calls`）；4-5 端到端測試。正式環境部署需使用者核准。
7. [x] PHASE 5 網站（驗收：`autopilot/PHASE5_acceptance_report.md`）：`frontend/` 7 頁＋`aqt/api/web.py`；Playwright 23 過。正式部署需使用者核准。
8. [x] PHASE 6 自主學習：每日／每週／每月檢討、研究提案、版本循環、過度擬合檢查。
9. [x] 回測引擎加入停損／移動停利與市場環境濾網，讓風控類研究提案也能自動檢驗（引擎 2.1.0）。
11. [x] 修正休市日曆同步：`holidays_request` 改用 `date=YYYY0101`（`queryYear` 被證交所忽略，2026 年休市日沒寫入）；`sync_calendar` 拒收別年的表。合併後在使用者電腦重跑 `sync-calendar --year 2026`。
10. [~] PHASE 7 長期穩定（驗收：`autopilot/PHASE7_acceptance_report.md`）：雲端混沌測試與 39 日連續運作測試 ✅、唯讀 `sim-audit` ✅；12/25 已部署（兩個模擬帳戶、網站）；**正式環境連續 20 個交易日觀察：從 2026-12-28 起**。

## 部署安全修正（`claude/deploy-safety`，待審）
- [x] migration 不再由 start、compose up、重開機或服務重啟執行；版本不符時拒絕（`schema_guard.py`、`migrate.ps1`）
- [x] 正式映像不可變：`aqt-backend:main-<commit>`（`build-release.ps1`），compose 正式服務無 `build:`
- [x] 回復政策：有紀錄後只能從備份還原；`rollback-check` 把關；文件列出 downgrade 會遺失的稽核資料
- [x] 全部資料表筆數與內容比對（`table-audit`、`table-compare`、`backup.ps1 -Verify`）
- [x] 隔離沙箱演練：完整複本，migration、API、scheduler、補抓用 main `cbd07ba` 映像；防護與回復用 PR 映像（`evidence/2026-11-05_deploy_safety_rehearsal/`）
- [ ] 使用者審查並合併本 PR
- [ ] 合併後建立含防護的 main 映像，於沙箱重跑防護步驟
- [ ] 使用者授權後才套用 0004／0005（`evidence/MIGRATION_PLAN_0004_0005.md`）
- [x] 查明 job 2065 實際結果：DATA_COMPLETE（`evidence/2026-11-05_job_2065_reconciliation/`）
- [x] **暫行檔案證據完成**：唯讀查核、逐列比對 8,838 列、雜湊鏈 `reconciliation_ledger.jsonl`（不會讓 integrity-check 放行）
- [ ] **正式資料庫 reconciliation 尚未授權**：核准 0005a 後才寫入 job 2065 的事件（正式庫目前尚無此紀錄）
- [x] `save_issues` 每次重跑都新增相同品質問題：已修正，同一問題只記一次（phase5 分支）
- [ ] 正式庫既有 63 筆重複品質問題的清理（需使用者核准）
- [ ] PR #8 的 0006 改接在 0005a 之後
- [ ] 法人、融資券、估值的 `available_at` 是規則時間，修訂值可能晚於它；使用這些資料前要先處理

## reconciliation 審查（2026-11-07）
- [x] 2026-11-02 殘留 RUNNING 工作（job 2065）的獨立審查包：識別、資料集、寫入範圍、查核 SQL、append-only、readiness 真值表、重複執行、隔離（`evidence/2026-11-07_reconciliation_review/`）
- [ ] 正式庫 reconciliation 仍**未授權、未做**；下一步：等待獨立審查；任何推送、合併、migration、正式庫寫入、重啟或部署均需使用者另行核准

## 未關閉風險：future-data-leak（法人資料修訂時間）— 狀態：PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護；研究 CLI 在未設定研究登入時僅有應用層（C3 未成立）（角色提案已改為對五張表 fail closed，資料庫端窄介面只有提案；C3 不成立；入口已有直接測試；詳見 REVIEW_STATUS.md）（前兩項已實作待再審，第三項為硬限制；非 production 防護；見 SOURCE_OF_TRUTH.md；修正尚未進入 PR #7、#8、#9）
- [x] 整合前交接：`PIT_INTEGRATION_PLAN.md`、`SOURCE_OF_TRUTH.md`、`PIT_ZIP_MANIFEST_VERIFICATION.md`（71/71 相符）
- [x] 審查可追溯性：`REVIEW_STATUS.md`（版本控制版快照）、`INDEPENDENT_REVIEW_REQUEST.md`（審查請求，非核准）、manifest 文件補上 `E:/aqt-integ` 基準與保留理由
- [x] 審查發現處理：`raw_payloads`、`data_quality_issues` 移出研究允許清單，改窄介面（`observed_payloads`、`quality_view`），+29 項測試（PIT 354 passed，五組 seed 一致）
- [x] 新暫時整合 `E:/aqt-integ-pit2`（PR #7 → #9 → PIT `b2f7b91` → PR #8）：PIT 360 passed、整合 436 passed（各 5 個種子）；禁止表集合優先於允許清單；observed-data 逐向量測試
- [x] 審查證據：`INTEGRATION_CONFLICT_REVIEW.md`（8 個衝突逐一審查）、獨立唯讀 verifier（`verifier/verify_review_package.py`）與完整輸出
- [x] 第五輪：`ops/research_role.sql` 對五張受限／衍生表完全沒有權限（靜態測試 12 項）；資料庫端窄介面 `0005c_research_api.py` 與 `DB_SIDE_INTERFACE_PROPOSAL.md`（只有提案）；CLI 入口規則測試（PIT 7 項）與整合專屬 CLI 直接入口測試 7 項；PIT 379 passed、整合 462 passed（各 5 個種子）
- [x] 第六輪：`raw_payload_marker(decision_at)` 與 `quality_view(known_at)` 必填 cutoff（缺值／naive 拒絕）；資料指紋與資料版本截止於視窗最後決策時間；提案 `0005c` 缺 cutoff 即 RAISE；`tests/test_pit_cutoffs.py` 22 項；隔離測試（每個種子獨立 compose 專案）；PIT 401 passed、整合 484 passed（各 5 個種子）
- [x] 第七輪：`raw_payload_marker(decision_at, since, as_of)` 與 `observed_payloads` 同契約（窗口外的合法 payload 不改變 marker／資料版本）；`backend/ops/privilege_check.py` 在拋棄式 PostgreSQL 以 `aqt_research` 實連取證（43 項，不證明 C3）；研究 CLI 一律標示「僅應用層、C3 未成立」並新增 `AQT_RESEARCH_REQUIRE_LOGIN` 拒絕模式；PIT 438 passed、整合 525 passed（各 5 個獨立專案）
- [ ] 仍待處理：資料庫角色與資料庫端窄介面套用（未授權；套用角色而沒有窄介面會讓研究命令停擺）；同程序策略信任邊界（文件化硬限制，獨立 runner／資料庫角色未授權）；quality 來源欄位（提案）；整合修補尚未成為 PR commit
- [ ] **下一步：等待獨立程式碼與證據再審；任何合併、migration、部署或刪除工作樹均需使用者另行核准**（`E:/aqt-integ` 須保留）
- [x] 查明 2026-11-02 差異（`evidence/2026-11-05_institutional_pit/`）
- [x] 暫時封鎖：`institutional_trades`、`margin_trades`、`valuations` 不得用於任何研究
- [x] `institutional_as_observed` 與回歸測試
- [x] 回測、樣本外、Walk-forward、選股、DataView 入口封鎖（186 passed）
- [x] 單一來源 guard 接到 repository、API、quality、integrity；因子研究在本機整合中驗證，不需 patch
- [x] 查明 PIT + PR #9 整合 6 項失敗；暫時整合 301 passed，5 組 seed 獨立執行一致
- [x] `ensure_securities` 順序改為穩定排序（只在 PIT 分支，main 還沒有）
- [ ] 把 `integration_fixes.patch` 帶進正式整合：PR #7、#8、#9 都還沒改
- [x] 依賴基準：`requirements.lock` + 基底映像 digest（沒有套件雜湊）
- [x] guard 改為資料表物件辨識；研究內原生 SQL fail closed
- [x] 稽核收斂到 `@audit_only` 服務（只回摘要）
- [x] 受控研究資料邊界（ResearchSession）、匯入圖與語法測試、研究登入掛鉤
- [x] 鎖定檔加 sha256、從零重建驗證
- [ ] 研究外的原生 SQL 仍不分類；同一程序有意繞過無法隔離；真正封鎖需要資料庫角色 `backend/ops/research_role.sql`（提案，未授權）
- [ ] 正式解法：`FUTURE_SOLUTION_DESIGN.md`，只有設計
- [ ] **風險未關閉**：`institutional_trades` 仍只留最新版，舊版只存在 `raw_payloads`
- [ ] 歷史法人資料沒有修訂時間，目前不得用於任何研究
- [ ] 審查、合併與 migration 都未授權

## PHASE 1 條件式驗收 — 狀態說明
「條件式」= 程式與部署流程完成、真實來源在本機（台灣家用 IP）驗證可用，但下列資料缺口尚未補齊或尚無官方來源。缺口補齊並經使用者驗收前，**不得進入 PHASE 2**。

### 尚未解決的資料缺口
| # | 缺口 | 影響 | 目前處理 |
|---|---|---|---|
| ~~G1~~ | ~~2019 起全量回補~~ | — | ✅ 2026-11-02 10:47 完成：2019-01-01～2026-10-31，行情/法人/融資券/本益比 0 缺日、月營收 186/186 月、0 失敗、0 次被擋（`evidence/2026-11-01_local_deploy/integrity_post_full_backfill.md`） |
| ~~G13~~ | ~~`move_exceeds_limit` 957 筆未逐筆確認~~ | — | ✅ 2026-11-03 全部分類：除權息 312、新上市前五日 91、ETF 無漲跌幅（未驗證，阻擋回測）554、未解釋 0；抽樣 25 筆以個股報表獨立比對全部相符。發現並修正「除權息日遇颱風休市」（2019-08-09、2023-08-03、2024-07-24/25、2026-07-10）|
| ~~G2~~ | ~~本機尚未安裝 Docker Desktop / WSL2 / Git~~ | — | ✅ 2026-11-01 已安裝（Docker 4.97 / Engine 29.9.2、Git 2.56），部署已啟動 |
| G3 | 過去年度休市日：TWSE 只提供當年度 | 過去年度以「實際有無行情」推斷 | 已實作；`integrity-check` 列出未解析的平日 |
| ~~G4~~ | ~~TPEx 除權息~~ | — | ✅ TPEx exDailyQ 2019–2026 共 8,230 筆；還原因子、前收、指標已重算 |
| G5 | TPEx 指數（櫃買指數） | 上櫃大盤狀態無資料 | 未處理 |
| ~~G6~~ | ~~處置／全額交割／暫停交易~~ | — | ✅ 處置（上市 1,616、上櫃 1,974 筆區間）、變更交易／全額交割、分盤、管理、停止交易（每日清單 1,899 天）、暫停交易；`tradability.blocked_securities()` 由 `build_universe()` 套用 |
| G7 | 歷史財報與實際公布時間 | 公告時間未取得者不得用於基本面回測 | ✅ 2026-11-03 完成：15,374 次電子文件查詢全部完成；54,729 筆（98.9%）有實際上傳時間（`pit_reliable=true`）；618 筆查無紀錄 → 永久排除，`fundamental_backtest_ready=false` |
| ~~G8~~ | ~~減資、分割、面額變更~~ | — | ✅ 減資 333、面額變更 24、ETF 分割/反分割 11 筆；TPEx ETF 分割未接（ETF 不在股票池）|
| G9 | 下市日期官方來源 | 以「最後出現日」推定 | 未處理 |
| G10 | 歷史月營收無實際公布日 | `available_at` 用法定期限（次月 10 日）推定 | 規則已實作；屬保守估計 |
| G11 | TWSE MIS 盤中延遲快照 | 未接排程、未宣稱即時 | PHASE 3 一起做 |
| G12 | FinMind 備援 adapter | 官方來源被擋時無備援 | 未處理；本機 IP 目前不需要 |

### 2026-11-02～03 缺口修正 PR（`claude/phase1-gap-fixes`）新增限制
| # | 限制 | 處理 |
|---|---|---|
| L1 | ETF 是否有漲跌幅限制無官方清單可驗證 | 554 筆 ETF 異常 `blocks_backtest`（ETF 本來就不在股票池） |
| L2 | ~~財報公告時間回補中~~ | ✅ 2026-11-03 完成（15,374/15,374） |
| L3 | 少數公司（每年約 50–90 家）電子文件查無財報上傳紀錄 | 永久 `pit_reliable=false`，不得用於基本面回測 |
| L4 | TPEx 暫停交易只由每日「停止交易」欄位涵蓋，無獨立區間查詢 | 已足以排除當日 |
| L5 | 處置隔日生效以「公布日 18:00 可得」計 | 保守處理 |
| L6 | 回測／模擬引擎尚未存在（PHASE 2/3） | 已以 `build_universe()`、`latest_statements_as_of()` 為唯一入口，寫入 CLAUDE.md 規則 |

## release-review gate（2026-11-07，只整理既有成果；不新增功能）
- [x] `evidence/2026-11-07_release_review/`：RELEASE_REVIEW_MANIFEST（md＋json）、JOB_2065_APPROVAL_CHECKLIST、MIGRATION_DECISION_TABLE、REVIEWER_MATERIAL_INDEX；PR #7／#8／#9 遠端 head 各自隔離實跑 153／154／165 passed（單 seed）
- [x] 全新臨時目錄重驗：11 個 zip 雜湊與 CRC 全部相符；刻意差異（改一個空白並重寫 SHA256SUMS、或移除 SHA256SUMS）被 verifier 偵測；PIT／snapshot verifier 的時點檢查因整合樹前進而失敗（已說明）
- [x] **verifier 加固**（commit a087ab2）：缺清單／壞 JSON／未知工具版本／缺檔／extra／commit 不存在／非 zip 一律非零結束碼＋可讀訊息；回歸 60 案例全部符合；PIT／snapshot／baseline 的整合樹時點假陽性已修正（記錄保留）
- [x] PR #7／#8／#9 source review package（`data/reports/PR{7,8,9}_source_review.zip`）：確切 head／base、可重算 diff SHA-256、SHA256SUMS、原始測試輸出、獨立 verifier；PR #9 的 review base＝PR #7 head；舊 zip 保留為歷史參考
- [ ] **G1–G11 全部等待人類決定**；本機 deploy-safety +1、job-reconciliation +5 commit 尚未推送；整合補丁 1–7 不是任何 PR commit
- [ ] job 2065 正式 `--record` 前：核准者逐項確認 JOB_2065_APPROVAL_CHECKLIST 的指紋（未授權）

## ▶ 下一步（依序）
1. [x] 雲端環境開放交易所網域、GitHub App 安裝（2026-10-31）。
2. [x] `check-sources`：每日行情/法人/融資券/本益比（上市+上櫃）、除權息、休市日、公司清單、月營收、財報（上市+上櫃）全部 ok，並逐欄比對真實值（`tests/test_real_payloads.py`）。
3. [x] 決定長期部署主機：**使用者自己的 Windows 電腦（台灣家用 IP）**，Docker Desktop 常駐（2026-10-31）。雲端資料庫只是暫存，不是正式資料。
4. [x] 本機持久化部署流程：`docker-compose.yml`（external volume `aqt_pgdata` + `data/raw`、`data/logs`、`data/reports`、`backups` 綁定）、`scripts/*.ps1`（啟動、停止、備份、還原、健康檢查、回補、測試）、README。
5. [x] 家用 IP 重新驗證 MOPS 歷史月營收（2026-10-31 13:57 台北）：上市/上櫃 2019-01、2021-06、2024-12、2026-09 共 8 頁全部 HTTP 200、無安全警示頁，解析 748～997 筆；原始頁與 sha256 在 `evidence/2026-10-31_home_ip/`。同時 TWSE T86 / MI_MARGN 2019-01-02、ISIN 一覽表、OpenAPI 皆可連線（雲端 IP 被擋的端點在本機都正常）。
6. [x] 2026-11-01：`start.ps1` → `test.ps1`（97 passed）→ `health.ps1`（28/28 OK）→ 容器重建驗證 → `backup.ps1 -Verify` / `restore.ps1` → smoke 回補（2019-01-02～01-11 完整）→ `backfill.ps1 start`（20:00 台北啟動，先做 pre_backfill 驗證備份與完整性基準）。
7. [x] 全量回補完成（2026-11-02 10:47，約 14.8 小時）；`integrity-check` Complete=True；回補後做驗證備份。**等待使用者驗收 PHASE 1。**
8. [ ] 使用者驗收 PHASE 1 後才開始 PHASE 2。

## PHASE 0 — 架構與規劃 ✅
- [x] 環境檢查（Python 3.13、Node 22、PostgreSQL 16、Docker CLI；無 Docker daemon；交易所網域被網路政策封鎖）
- [x] 專案資料夾與 git
- [x] CLAUDE.md、PROJECT_SPEC.md、ARCHITECTURE.md、ROADMAP.md、TASKS.md、TEST_PLAN.md、CHANGELOG.md
- [x] 完整資料庫設計（41 張表，涵蓋 PHASE 1–7）+ `docs/DATABASE.md`
- [x] 稽核觸發器（只能新增、雜湊鏈、策略版本不可改、模擬限定 CHECK）

## PHASE 1 — 台股資料中心 🟡 條件式驗收
- [x] 證券主檔：ISIN 一覽表（上市/上櫃，Big5）、下市標記（不刪除）、回補中遇到的已下市代號自動建檔
- [x] 歷史行情：TWSE MI_INDEX（新舊兩種格式）、TPEx dailyQ（新站 tables + 舊站 aaData）
- [x] 指數：加權指數與類股指數（TWSE）
- [x] 成交量／成交金額／筆數
- [x] 除權息（TWSE TWT49U）→ 參考價、還原因子
- [x] 昨收（含除權息參考價）、漲跌停價、跳動點規則
- [x] 技術指標：MA5/10/20/60、KD(9)、RSI6/14、MACD、布林、ATR14、量均線、量比、20/60 日高低
- [x] 三大法人（TWSE T86、TPEx）
- [x] 融資融券（TWSE MI_MARGN、TPEx）
- [x] 本益比/殖利率/淨值比（TWSE BWIBBU_d、TPEx peQryDate）
- [x] 月營收（OpenAPI 最新月 + MOPS 歷史 HTML 回補）
- [x] 財報（OpenAPI 最新一季損益表、資產負債表：營收、毛利、營益、淨利、EPS、毛利率、營益率、資產負債權益）
- [x] 盤中延遲快照 parser（TWSE MIS，量測並保存延遲秒數；**未接入排程，未宣稱即時**）
- [x] Point-in-time `available_at` 規則
- [x] 原始回應保存（gzip + sha256 + 時間）
- [x] 資料品質檢查：OHLC 邏輯、非正價格、有量無價、零量、超過漲跌幅、筆數驟減、法人加總
- [x] 安全模式（行情失敗/日期不符/資料不完整）與通知
- [x] 可交易股票池（排除：非普通股、當日無成交、品質錯誤、歷史不足 60 日、價格 < 10、20 日均成交值 < 1,000 萬）
- [x] 休市日（TWSE 行事曆）+ 實際資料推斷的交易日
- [x] 排程（APScheduler）+ 重啟補跑 + job_runs + heartbeat
- [x] 唯讀 API：health、sources、coverage、quality、jobs、notifications、stocks、prices、indicators、institutional
- [x] CLI、Dockerfile、docker-compose
- [x] 真實來源驗收（2026-10-31）：修正 TPEx 行情網址（`dailyQ`→`otc`）、TPEx 財報英文欄位、ISIN 安全警示頁偵測 + OpenAPI 公司清單備援、未解決 3xx 重試；真實回應精簡後放 `tests/fixtures/real/`
- [x] 本機部署：持久化 volume、原始回應雙份保存（DB + `data/raw`）、檔案日誌、備份/還原（含還原驗證）
- [x] `health-check`：TWSE、TPEx、OpenAPI、ISIN、MOPS、MIS 逐端點記錄 HTTP 狀態、轉址、格式、筆數、延遲、是否安全警示頁
- [x] `backfill-full`：可中斷、可續傳、進度存 DB、被擋自動冷卻重試、ETA；`backfill-status`
- [x] `integrity-check`：各表筆數、行情缺日、法人/融資券/本益比缺日、月營收缺月、原始回應 sha256 抽驗、可重跑日
- [~] ISIN 一覽表：雲端 IP 被擋；**本機家用 IP 可連線**（2026-10-31），本機部署後主檔改由 ISIN 取得
- [ ] 過去年度休市日：TWSE 只能查當年度；過去以實際資料推斷（已實作）
- [ ] TWSE MIS 盤中快照：雲端回 502，尚未驗證
- [ ] TPEx 除權息（目前只有 TWSE TWT49U；上櫃股票的還原權值尚未處理）
- [ ] TPEx 指數（櫃買指數）
- [ ] 處置股／全額交割股／暫停交易名單（股票池排除用）
- [ ] 歷史財報回補（MOPS 歷史查詢或 FinMind；含實際公布日）
- [ ] 減資、分割、面額變更的還原（TWSE TWTAVU 等）
- [ ] 下市日期官方來源（目前以「最後出現日」推定）
- [ ] FinMind 備援來源 adapter
- [ ] 盤中快照排程（PHASE 3 一起做）
- [x] Docker 映像實際建置測試（2026-11-01 本機）
- 2026-10-23（五）、10-26（一）TWSE 與 TPEx 都回「沒有資料」→ 記為休市（observed_data）。

## PHASE 2 — 量化研究與回測 🟡 技術面回測骨架完成，待使用者驗收（分支 `claude/phase2-backtest`）
使用者限制（2026-11-03）：只做技術面；`fundamental_backtest_ready=false` 時財報不得被任何回測、訊號、策略使用；不做 PHASE 3/4、網站、實盤；不得宣稱策略有效或可獲利。
- [x] 策略介面：策略只拿到 `DataView`（`trade_date <= t` 且 `available_at <= t 18:00`），無資料庫連線（`aqt/research/dataview.py`）
- [x] 回測引擎：事件驅動日頻；T 日收盤後決策 → T+1 開盤成交；漲跌停開盤鎖住不成交；成交量參與率上限；整張；賣單重試；下市以最後收盤出場；公司事件保留市值（`engine.py`）
- [x] 股票池：只能從 `build_universe()` 取得（處置、全額交割、分盤、管理、停止/暫停交易、未解釋異常、流動性）；成交日有限制者不得新買
- [x] 成本模型：手續費 0.1425%（最低 20）、證交稅 0.3%/ETF 0.1%、滑價依 20 日均成交值分級、跳動點（`costs.py`）
- [x] 時間切分、樣本外、Walk-forward（`splits.py`、`evaluation.py`）
- [x] 績效：總報酬、CAGR、波動、Sharpe、最大回撤與期間、勝率、平均盈虧、期望值、Profit factor、成本拆解、週轉率、曝險、相對 TAIEX
- [x] 不可竄改紀錄：migration 0004 觸發器；策略版本＋參數雜湊＋資料版本＋程式指紋＋執行時間＋結果雜湊＋免責聲明（`records.py`）
- [x] 基準策略：`cash_baseline`、`ew_liquid_baseline`；最小技術範例：`ma_trend_momentum`
- [x] 真實資料乾跑（不寫紀錄，2024 年、Walk-forward 2023-07～2024-12）：三個策略兩次執行結果雜湊相同
- [x] 引擎在 technical_backtest_ready=false 時拒絕執行；每次執行記錄當下 readiness
- [x] 評分分位 vs 未來報酬驗證（`factors.py`，24 組，Holm 校正，`evidence/PHASE2_research_report.md`）
- [x] 候選登錄、市場環境分析、晉級規則（`registry.py`、`regimes.py`、`promotion.py`）
- [x] 候選 `V1-bbe8a8a9` 審查：未通過 BACKTESTED，維持 CANDIDATE
- [ ] 0006 不得套用到正式庫，等 PR 審查與使用者授權
- [ ] 更多策略（突破、拉回、量能、法人）— 待驗收後
- [x] 2026-11-04 審查修正（7 項）：歷史均量上限、fail closed、不以事後資訊出場、股利模式＋報酬指數基準、連續資金 Walk-forward、資料內容指紋、公司事件 available_at
- [x] 2026-11-04 第二輪審查修正（4 項）：known_at 明確化、品質問題 effective_at＋NEEDS_RERUN、再平衡排程跨視窗、基準市場範圍
- [ ] 阻擋中的品質問題改判為不阻擋時，歷史股票池會跟著解除（目前只標 NEEDS_RERUN，未保留解除時間）
- [ ] 驗證可用的全市場總報酬基準（例如寶島股價報酬指數的涵蓋範圍）
- [ ] migration 0004、0005 尚未套用到正式資料庫（等部署安全修正 PR 與使用者授權）
- [ ] G9 官方下市事件（目前：無法交易持股凍結並標示不可用）

## PHASE 3–7 ⏳
見 ROADMAP.md。

## 已知問題 / 決策紀錄
- 2026-10-31（晚）：決定以使用者 Windows 電腦（台灣家用 IP）為常駐開發、資料收集、模擬交易環境。PostgreSQL 用 external named volume（Windows 綁定掛載對 PostgreSQL 資料目錄權限/效能不佳），其餘（原始回應副本、日誌、報告、備份）綁定到專案資料夾方便直接檢視。回補以 `system_state` 存進度，不新增資料表（不需新 migration）。
- 2026-10-30：開發用雲端環境無法連到 twse/tpex（proxy 403）。決策：先以「官方格式」合成資料離線測試整條流程，真實驗收移到可連線主機。
- 2026-10-31：連續請求太快（含兩個回補程序同時跑）後，TWSE T86 等端點約 10 分鐘全部回安全警示頁。決策：節流預設 3→5 秒、安全警示頁視為 `SourceBlockedError`（不重試、不硬打）、回補加 `--only-missing` 續傳。
- 2026-10-31（下午）：網域開放後驗收。`volume_without_close` 在真實資料出現（如 1538 只有盤後定價成交、收盤為 --），維持 ERROR＝當日不可交易，屬正確行為。2063 世鎧 10/28 漲跌超過 10%，推測為上櫃除權息（TPEx 除權息尚未接）。
- 2026-10-31（上午）：新雲端環境仍封鎖 www.twse.com.tw、www.tpex.org.tw、isin.twse.com.tw、openapi.twse.com.tw、mopsov.twse.com.tw、mis.twse.com.tw（proxy 403，WebFetch 亦無法解析）。基準測試 75 passed。需在環境 Network access 的 Allowed domains 加入上述 6 個網域才能做真實驗收；GitHub push 403，需安裝 Claude GitHub App。
- 2026-10-30：選 APScheduler 而非 Celery：單機、無 Redis、狀態在 PostgreSQL 足以重啟恢復。
- 2026-10-30：KD 採台灣慣用 1/3 平滑、起始 50；MACD 用收盤價（非 DI 價）。
