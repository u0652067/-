# CHANGELOG

## [0.15.2] — 2026-12-25 — 修正休市日曆同步
- 錯誤：`twse.holidays_request` 送 `queryYear=<民國年>`，證交所忽略這個參數，回傳的是最新一年（2027）的表，所以 `sync-calendar --year 2026` 沒寫入任何 2026 年休市日，12/25 行憲紀念日沒有標成休市。
- 修正：改送 `date=YYYY0101`（已對證交所實測，115 年表涵蓋 2026-01-01～12-25）。`sync_calendar` 只寫入要求那一年的日期；整張表都是別年時記為 ERROR、來源標記失敗並丟出錯誤，不再默默寫錯年。
- 測試：`tests/test_calendar_sync.py`（SYNTHETIC 表）。
- 對 2026-12-25 的影響：無。當天抓行情會得到「無資料」，排程記為 SKIPPED，不開安全模式。

## [0.15.1] — 2026-12-24 — 上線手冊
- `docs/DEPLOY_PHASE3_7.md`：PHASE 3～7 正式環境上線步驟，內容包括：
  - 要核准的事項：PR、migration 0004～0006、帳戶、Claude 金鑰與預算、網站權杖。
  - 建映像、備份與升級、初始化（`integrity-check`、開帳戶）。
  - 每日排程與失敗時的行為、連續 20 個交易日觀察清單（`sim-audit`）、還原方式。
  - 只寫文件，不動正式環境。PHASE 3～7 沒有新增 migration。

## [0.15.0] — 2026-12-24 — PHASE 7-2：連續運作測試；修正行情失敗日的掃描
- `tests/test_long_run.py`：直接呼叫排程本身的工作函式，用模擬時鐘連跑 39 個交易日，期間注入行情失敗 4 次、模擬當掉 3 次，沒有人工介入。
  - 每個帳戶每天都有紀錄；出事帳戶與對照帳戶完全相同；雜湊鏈與帳務稽核全過。
  - 每日、每週、每月檢討與研究循環都自動產生。
- 修正（`jobs/scheduler.py`）：選股掃描每天只存一次、不重算，但以前行情失敗那天 18:10 仍會執行，用不完整的資料定案（測試中只涵蓋 3 檔，正常是 7 檔）。現在只在當天資料更新成功後才掃描；22:15 補抓成功後自動補掃。
- 驗收報告：`autopilot/PHASE7_acceptance_report.md`。正式環境連續 20 個交易日需要先部署（需使用者核准）。

## [0.14.0] — 2026-12-24 — PHASE 7-1：混沌測試與帳務稽核
- `aqt/sim/audit.py`（唯讀）：
  - 重算四張雜湊鏈表（交易決策、委託事件、成交、現金帳）每一列的雜湊與前後連結。
  - 檢查每個模擬帳戶：現金帳逐筆餘額、成交淨額與現金帳一致、持倉等於成交累計。
  - 只回報問題，不修改資料。
- CLI `sim-audit`：輸出 JSON，有問題時結束碼為 1。
- `tests/test_chaos.py`（走真正的排程路徑：資料更新 → 模擬），5 個情境：
  - 流程中途當掉：寫入第一筆成交後丟出例外。
  - 流程被強制停止：SystemExit。
  - 排程停 4 個交易日後補跑。
  - 同一天重跑。
  - 行情來源中斷：進安全模式，模擬等資料補齊再依序補跑。
  - 結果都和沒出事的對照帳戶完全一致：成交、決策、每日權益、現金。雜湊鏈與帳務稽核全過。
  - 安全模式下不開新倉、停損照常出場。
  - 稽核會抓到繞過觸發器的竄改。
- 修正：`evolve` 指令的結果原本會印兩次。

## [0.13.1] — 2026-12-24 — 資料品質問題不再重複記錄
- `quality.save_issues`：同一天重跑檢查時，相同的問題（檢查項目、資料集、股票、日期、內容都相同）只記一次；內容不同的發現仍會新增。之後人工檢討加上的 `review` 欄位不影響比對。回傳值改成實際新增的筆數。
- 正式庫已有的 63 筆重複不在這次刪除；清理需要您核准，屆時另寫一次性的處理步驟。
- 測試：新增 1 個。

## [0.13.0] — 2026-12-24 — 網站：AI 學習中心顯示研究循環
- `/api/research`：每個提案附上被測試的版本（參數、階段、停在哪一關），以及每一筆晉級紀錄；過度擬合檢查列出 Deflated Sharpe、試驗數、鄰近參數穩定比例。
- 研究循環：每個版本自己的提案列也會寫上「通過全部關卡／停在某關（原因）」。原提案不再指向單一版本，通過的版本 id 寫在結論裡。
- EARLY_ADVERSE 提案：評分策略改測提高 `min_score`（只買分數更高的股票）。
- 網頁 `/learning` 新增「策略版本循環」區塊；沒有資料時顯示「尚無資料」。
- 測試：後端 2 項新增；Playwright 25 passed（桌機＋手機），E2E 種子資料加跑一次研究循環。

## [0.12.0] — 2026-12-24 — 回測引擎 2.1：停損、移動停利、市場環境濾網
- 回測引擎（`ENGINE_VERSION` 2.1.0）新增三個選用的策略參數：`stop_loss_pct`、`trailing_stop_pct`、`avoid_regimes`。
  - 停損和移動停利只看收盤價判斷，隔天開盤賣出，規則與模擬帳戶相同（有測試逐格比對）。
  - 市場環境濾網：指定的環境下不開新倉，每筆被擋下的買進都有紀錄。
  - 沒有設定這些參數時，結果與 2.0 完全相同。
- 研究循環（`aqt/review/evolve.py`）：
  - STOP_WHIPSAW：以帳戶現在的停損為起點，測試放寬的停損。
  - GAVE_BACK：測試加上移動停利。
  - REGIME_LOSS：測試避開虧損的那種市場環境。
  - 變體都以帳戶自己的出場規則為起點；只有 REGIME_LOSS 在不知道是哪種環境時，標「尚未檢驗」並寫明原因。
- 文件：`docs/BACKTEST.md` 每日事件順序。

## [0.11.0] — 2026-12-24 — PHASE 6：自主學習
- 6-1 `aqt/review/daily.py`：每日檢討。每筆平倉交易記下進出場原因、預期與實際、最大有利／不利變動，並標上錯誤標籤（停損、提早不利、獲利回吐等）。只用當天已知的資料，存成只能新增的 `reviews`。
- 6-2 `aqt/review/period.py`：每週／每月檢討。統計每一筆交易（失敗的也算），規則有最低樣本數；找到弱點就開研究提案，同一帳戶同一弱點只開一個。
- 6-3 `aqt/review/evolve.py`：策略版本循環。
  - 提案會產生新的不可改版本，依序過 回測 → 樣本外 → 過度擬合檢查 → Walk-forward 四關，停在第一個沒過的關卡；每個結果（過或沒過）都寫進 `strategy_stage_changes`。
  - 過度擬合檢查：Deflated Sharpe ≥ 0.95（同一提案的所有變體算一族試驗），以及參數鄰近值穩定比例 ≥ 0.5。
  - 只改研究紀錄，不改模擬帳戶；正式帳戶仍要操作者指定 WF_REVIEWED 版本才會換。
  - 回測引擎還不能模擬停損、移動停利與市場環境濾網，這類提案標「尚未檢驗」並寫明原因，維持 OPEN。
  - 排程每週六 09:00 `evolve`；CLI `evolve`。
- 6-4：完整循環端到端測試（模擬交易 → 每日檢討 → 月檢討 → 提案 → 新版本 → 關卡 → 結論）。
- 測試：`tests/test_review.py` 12 個；後端全套 308 passed、1 skipped。

## [0.10.0] — 2026-12-24 — PHASE 5：網站
- 後端 `aqt/api/web.py`：
  - 帳戶設定讀寫與歷史、開啟／暫停／恢復模擬帳戶、`/api/dashboard`、`/api/strategies`、`/api/research`。
  - 寫入需 `AQT_API_WRITE_TOKEN`（未設定一律拒絕）。只能開 SIMULATION 帳戶，沒有券商路徑。
- 網站 `frontend/`（Next.js 16 + TypeScript）：
  - 7 頁：總覽、模擬交易、持倉與績效、策略中心、AI 學習中心、選股掃描、設定。
  - 有桌機與手機版。只顯示 API 資料，沒有資料顯示「尚無資料」，每頁標示模擬與非即時。
  - `/api/*` 在執行時轉發到 `AQT_API_URL`。
- 部署設定：`frontend/Dockerfile`（基底映像固定 digest，依 lockfile 安裝）；docker-compose 新增 `web` 服務（profile `web`，只綁 127.0.0.1）。
- 測試：
  - 後端新增 8 個，全套 296 passed。
  - Playwright 端到端 23 個 passed：桌機＋手機，對真後端加 SYNTHETIC 資料庫（`tests/test_web_e2e_seed.py`）。
## [未發布] — 2026-12-24 — 法人防護分支併入目前 main（PR 待審，未合併）
- 本機分支 `claude/pit-institutional`（55 個 commit）以 merge 方式併到目前 main，保留全部歷史與審查證據。
- 規則對齊：
  - 股票池門檻改用程式常數（`universe_rules`），回測仍凍結在設定裡；
  - `research-registry`、`factor-study` 改走研究連線；
  - PHASE 3/4 的新指令分類到 OTHER／AUDIT；
  - 每日掃描登記為 ScanRun／StockScore 的已審查使用者，並測試它不讀受限資料表；
  - 事後發現的資料問題標 NEEDS_RERUN，但不改變原決策時間的資料版本（依 PIT 設計）。
- 測試：雲端 588 個中，只有 2 個鎖檔／Dockerfile 測試因雲端是 Python 3.13 而失敗（正式容器為 3.12）。

## [0.9.0] — 2026-12-24 — PHASE 4-2～4-5：分數驗證、評分策略、Claude 決策摘要、端到端
- 4-2：每日掃描分數 `score_tech_v1` 加入因子研究（`factors.factor_table`，預設研究清單），沿用分位報酬、IC、Holm 多重檢定；研究裡的分數與掃描存下的分數完全相同（測試比對）。
- 4-3：新策略 `score_rank_v1`（掃描分數前 N 名、等權、每週調整），回測與模擬帳戶都能跑；它只是候選，正式帳戶仍需晉級到 WF_REVIEWED 以上才會交易。
- 4-4：`aqt/ai/summary.py` 每日決策摘要：Claude 只把程式已做好的決策改寫成繁體中文短文，不做、不改決策。每次呼叫寫入 `llm_calls`（模型、token、成本、狀態），呼叫前檢查每日預算 `AQT_LLM_DAILY_BUDGET_USD`（預設 1 美元）；沒有金鑰、超過預算、呼叫失敗或被拒時改存程式產生的摘要並寫明原因。存成只能新增的 `reviews`，每帳戶每天一筆；排程在模擬交易日後自動寫，摘要失敗不影響模擬。唯讀 API `/api/sim/accounts/{id}/summaries`。
- 依賴：新增 `anthropic==2.25.0`（官方 SDK）及其相依套件，`requirements.lock` 附 CPython 3.12 linux/amd64 wheel 雜湊。預設模型 `claude-opus-5-6`（`AQT_LLM_MODEL` 可改；此模型需要 30 天資料保留）。
- 4-5：端到端測試：掃描 → 評分策略收盤決策 → 隔天開盤成交 → 摘要 → 唯讀 API，全走排程路徑。
- 測試：新增 8 個（測試不呼叫真的 API）。

## [0.8.0] — 2026-12-24 — PHASE 4-1：市場環境與技術評分掃描
- `aqt/scan/score.py`：趨勢、動能（20 日報酬）、量能（5 日／20 日量比）、風險（20 日波動，越穩越高）各為橫斷面分位 0～100，加權成總分，同分依代號排序。只用技術面；財報、法人欄位留空（資料未就緒）。
- `aqt/scan/run.py`：每日掃描可交易股票池，寫入 `scan_runs`（排除原因計數）、`stock_scores`、`market_regimes`；同一天只算一次；只用 18:00 前公開的資料（DataView）。
- 排程 18:10（平日）；CLI `scan`；唯讀 API `/api/scan/latest`。分數標明「排序工具，不是獲利機率」。
- 測試：新增 6 個（排序正確、歷史不足不評分、同分固定順序、只算一次、之後的資料改變不影響當天分數、CLI 與 API）。

## [0.7.0] — 2026-12-24 — PHASE 3-4～3-6：每日模擬流程、排程、唯讀 API、與回測一致
- `aqt/sim/daily.py`：一個模擬交易日：先用今天開盤成交昨天的委託並入帳 → 收盤權益快照 → 停損／停利／移動停利出場 → 策略新決策（只用 18:00 前公開的資料），每筆先寫 `trade_decisions`（理由、風控結果、當時設定）再下委託，被拒絕的也保留 → 沒有好機會就記一筆 SKIP，不為交易而交易。
- 帳戶用途：`OFFICIAL` 只交易晉級到 `WF_REVIEWED` 以上的策略版本，沒有就每天觀望；`MECHANISM_TEST` 跑基準策略確認流程，每筆決策標明「不是策略證據」。
- `aqt/sim/jobs.py`＋排程 18:30（平日）：只在當天 `daily_update` 成功後才執行，前一天沒資料就等，不會跳過；排程重啟時依序補跑漏掉的日子。
- CLI：`sim-open`、`sim-run`、`sim-status`；API（唯讀）：`/api/sim/accounts`、`/equity`、`/decisions`、`/trades`，都標示「只做模擬、官方日資料開盤價、非即時」。
- `aqt/sim/report.py`：勝率、盈虧比、期望值只用已平倉交易計算；全部扣除成本。
- 一致性測試：模擬帳戶的每一筆成交與失效，用回測引擎的成交程式重算，股數、價格、手續費、證交稅、失效原因完全相同。
- 測試：新增 11 個；全套 275 passed。

## [0.6.1] — 2026-12-24 — PHASE 3-2、3-3：委託成交模擬、現金帳與持倉
- 成交規則抽成 `costs.simulate_open_fill`，回測引擎與模擬帳戶共用同一份（回測結果不變，回測與研究測試 49 全過）。
- `aqt/sim/orders.py`：委託 ≠ 成交。風控通過記 ACCEPTED、不通過記 REJECTED 並寫明規則；T 日收盤後決策、T+1 開盤成交；開盤漲停買不到、跌停賣不掉、成交量上限造成部分成交、當日委託未成交即失效；每個狀態變化寫入有雜湊鏈的 `order_events`。價格來源標示為官方日資料開盤價，不是即時行情。
- `aqt/sim/ledger.py`：開戶（只能是 SIMULATION）、現金帳附 T+2 交割日（跳過週末與休市日）、持倉平均成本含買進手續費、賣出產生平倉紀錄（停損／停利／移動停利／訊號）、每日權益快照（高點、回撤）、提供給風控的帳戶狀態。
- 測試：新增 12 個（資金守恆、T+2、只能新增的紀錄等），全套 263 passed。合成資料放在 `tests/fixtures/sim_market.py`。

## [0.6.0] — 2026-12-24 — PHASE 3-1：風控模組與使用者設定
- `aqt/sim/settings.py`：保守／平衡／積極三組預設，使用者的個別設定覆蓋預設；不合理的值拒絕；每次修改寫入 `account_settings_history`。
- `aqt/sim/risk.py`：每筆委託前的硬性檢查（安全模式、單日虧損、最大回撤、可交易股票池、整張、持倉數、單檔比例、可用資金、不可放空），拒絕時回傳是哪一條規則；停損、停利、移動停利訊號（收盤判斷、隔天開盤執行）。
- `tests/test_sim_risk.py`：18 個測試，證明初始資金、單筆比例、持倉數、單日虧損、最大回撤、停損、停利、移動停利、風險等級每一個都會改變行為。資料為合成。

## [0.5.0] — 2026-12-24 — PHASE 2 收尾：PR #7、#9、#8 合併
- 依序合併 PR #7（部署安全、可重現映像）、#9（中斷工作對帳、一筆工作只對帳一次、被停止的工作記為 FAILED）、#8（研究層、回測序列匯出、股票池門檻寫進設定）。
- migration 鏈 `0005 → 0005a → 0006`，單一 head；正式庫仍在 0003，尚未套用。
- 關閉已被 PR #6 取代的 PR #4。
- 測試：233 passed。
- 下一階段：PHASE 3 模擬交易引擎。

## [0.4.2] — 2026-12-23 — 回測證據可離線重算、股票池門檻寫進設定（分支 `claude/phase2-research`，待審）
- 每次回測都可匯出完整序列：每日權益、逐筆交易、每筆成交、基準指數序列，各自附 sha256；`results_hash` 與資料庫紀錄相同，可以對上（`records.series_export`）。
- `research_run` 會把每個回測的序列寫到 `research_series_<日期>/`，另有 `index.json` 列出檔案與各部分的雜湊。**舊的 11/05 證據沒有序列，要在您電腦上重跑一次才會產生。**
- 股票池流動性門檻（20 日均成交值、最低股價）成為 `BacktestConfig` 的欄位，寫進設定與所有雜湊；沒指定時，在建立設定當下從環境設定取值並固定。重跑時依紀錄的門檻，不受環境變數影響。
- `code_fingerprint` 納入 `research/dataview.py`。
- 新增 3 個測試；合入 PR #9 的不穩定測試修正。測試：230 passed。

## [0.4.1] — 2026-12-23 — PR #8 接在 PR #9 之後（分支 `claude/phase2-research`，待審）
- 合入 `claude/job-reconciliation`（PR #9，含 PR #7）；PR #8 的合併目標改為 PR #9 分支，依序合併 #7 → #9 → #8。
- migration `0006` 改接 `0005a`：鏈為 `0005 → 0005a → 0006`，只有一個 alembic head（新增測試）。
- `factor_studies` 納入回滾保護：有紀錄時禁止 downgrade（`AUDIT_RECORDS`、`DOWNGRADE_LOSES["0006"]`，新增測試）。
- 研究測試的 readiness 測試資料補上 `window`（PR #9 的截止日規則）。
- 測試：227 passed。不套用任何 migration，不動正式環境。

## [0.4.0] — 2026-11-05 — PHASE 2 研究層（分支 `claude/phase2-research`，待審）
- 候選登錄、因子驗證（IC、分位、Holm）、市場環境分析、晉級規則；migration 0006（未套用到正式庫）。
- 登錄計畫在暫存複本執行：候選 `V1-bbe8a8a9` 未通過 BACKTESTED（全期淨 Sharpe -0.14），維持 CANDIDATE。不構成任何策略有效的宣稱。
- 測試 154 passed。

## [0.3.5] — 2026-12-23 — 工作被停止時不再永遠卡在 RUNNING（分支 `claude/job-reconciliation`，待審）
- `job_run` 攔截 `SystemExit`／`KeyboardInterrupt`（`docker stop` 的 SIGTERM 會變成 SystemExit）：把該筆 `job_runs` 記為 FAILED（附 `interrupted` 與原因），再拋出原本的中斷，關機流程不變。寫入失敗只記錄錯誤，不蓋掉原本的中斷，也絕不記成 SUCCESS／PARTIAL。
- `alembic/env.py`：`fileConfig(..., disable_existing_loggers=False)`。原本在同一程序跑 migration 會把 `aqt` logger 關掉，之後的錯誤紀錄全部消失。
- 新增 `tests/test_runtime_job_run.py`（9 個離線測試，合成資料）。
- 測試：189 passed。不含 migration，不動正式環境。

## [0.3.4] — 2026-11-05 — 殘留工作對帳與 readiness 截止日修正（分支 `claude/job-reconciliation`，待審）
- 新增 `job_reconciliations`（migration 0005a，只能新增，尚未套用到正式庫）與 `reconcile-job`。不修改 `job_runs`。
- `integrity-check` 只有在該工作有 `DATA_COMPLETE` 紀錄時才放行。
- 新增 `technical_ready_through`；回測依結束日判斷資格，結束日晚於已檢查視窗時拒絕。
- 正式庫唯讀查核：job 2065 的 8 組資料、8,838 列與原始回應完全相符，無遺漏、無重複，結論 DATA_COMPLETE。先前寫的 9,840 列是算錯，已更正。殘留原因是 2026-11-02 22:15:34 的 `start.ps1` 部署，更正先前的 Docker Desktop 說法。
- 查核輸出實際寫入範圍、重複與遺漏、查核方法；`reconciliation_ledger.jsonl` 是 migration 授權前的暫行紀錄。
- 新增部署中斷、殘留 RUNNING、未對帳時回測不可用的回歸測試。
- 逐列比對輸出 `job_2065_row_by_row.csv`（8,838 列）、原始回應定位與內容雜湊。
- ledger 改為雜湊鏈：`entry_id`、`entry_sha256`、`method_version`、`tool_commit`、查核時間與寫入者；`reconcile-ledger-verify`。ledger 不影響 readiness。
- 0005a 新增 `method`、`method_version`、`verified_at` 與 `UNIQUE (job_run_id, evidence_sha256)`。設計見 `evidence/MIGRATION_0005A_DESIGN.md`。
- 暫行檔案證據已完成；正式資料庫 reconciliation 尚未授權，未寫入。
- ledger 驗證補上重複 entry_id、不合法狀態與結果；新增 known_at 回歸測試。
- 發現：法人資料修訂值的 `available_at` 是規則時間，目前回測未讀取，未來使用前要處理（`JOB_2065_INCIDENT.md`）。
- 測試 180 passed。
## [0.3.3a] — 2026-12-23 — 正式映像可重現（分支 `claude/deploy-safety`，待審）
- Dockerfile 以 digest 固定 `python:3.12-slim`，只用 `requirements.lock`（41 個套件，各附 sha256）以 `--require-hashes` 安裝；保留 `AQT_BUILD_COMMIT` 標籤。lock 與 digest 取自本機分支 `claude/pit-institutional`（已在您電腦上用同一映像跑過測試）。
- `build-release.ps1`：`git fetch origin` 失敗時停止，不再用可能過時的 origin/main 建映像。
- 新增 `tests/test_release_pins.py`（3 個靜態檢查）。測試 156 passed。雲端沒有 Docker，映像沒有在這裡實際建置。

## [0.3.3] — 2026-11-05 — 部署安全修正（分支 `claude/deploy-safety`，待審）
- PR #6 已合併，main `cbd07ba`。正式庫維持 0003，正式容器未重啟或重建。
- migration 只能經 `scripts\migrate.ps1`：需要 `-IHaveApproval` 與通過驗證的備份；`migrate` 服務移到 profile；`init-db` 需 `--apply-migrations`。
- `aqt/schema_guard.py`：版本不符時服務與資料庫指令拒絕啟動；CLI `schema-status`、`rollback-check`。
- 不可變映像：`build-release.ps1`、`AQT_IMAGE`、revision label；移除正式服務的 `build:`；`/api/health` 顯示 commit 與 schema。
- `aqt/table_audit.py`：全部資料表的筆數與內容雜湊；`backup.ps1 -Verify` 改比對全部資料表；`restore.ps1` 不再 migrate，新增 `-NoStart`。
- 回復政策：有紀錄後唯一標準回復是從備份還原。
- 隔離沙箱演練通過。第一輪抓到 PowerShell 吃掉 `docker inspect` 格式字串引號的錯誤，修正後重跑腳本步驟。
- 測試 153 passed。
## [未發布] — 2026-11-07 — review／verifier 工具加固與 PR source package（只改工具與材料；沒有交易、資料、migration、服務變更）
- 四個既有 verifier 加固：缺 `SHA256SUMS.txt`、壞 JSON、未知工具版本、期望 commit 不存在、缺檔、extra 檔、非 zip 都以非零結束碼與可讀訊息失敗（不再是 `KeyError`）；整合樹時點檢查改為「package 命名的 commit 存在、內容對應、是目前 HEAD 的祖先」，修正 PIT（2 項）與 snapshot（1 項）的時點假陽性（記錄保留於 `evidence/2026-11-07_release_review/revalidate_output/revalidate_summary_before_fix.json`）。
- 新增 `evidence/2026-11-07_source_packages/`：PR #7／#8／#9 source review package 的建包腳本與獨立 verifier（`--online` 可向遠端確認 head）、60 案例的 verifier 回歸；回歸發現並修正一個真缺口（README 被改且清單同步改寫會漏）。
- 更新 release manifest／材料索引／狀態：標明哪些 artifact 可作核准依據、哪些僅為歷史參考。
## [未發布] — 2026-11-07 — release-review gate（只整理文件與重驗；沒有程式、資料庫變更）
- 新增 `evidence/2026-11-07_release_review/`：待審單位的精確 branch／HEAD／base／完整 diff SHA-256／測試／依賴矩陣（PR #7、#8、#9、本機未推送 commit、PIT、整合補丁），job 2065 人工核准前置清單，migration／部署決策表（提案、整合測試 DDL、可正式 migration 分開），審查者材料索引與全新目錄重驗腳本。
- 發現並如實記錄：遠端 PR head 與本機分支不同（deploy-safety +1、job-reconciliation +5 未推送）；PR #9 包含 PR #7；PR #8 的 0006 與 PR #9 的 0005a 鏈衝突；PIT／snapshot verifier 的整合樹時點檢查在整合樹前進後失敗（預期）。
- 正式庫沒有任何改變；沒有推送、合併、migration、重啟或部署。

## [未發布] — 2026-11-07 — 轉回 reconciliation：獨立審查包（PIT 不再擴大）
- 新增 `evidence/2026-11-07_reconciliation_review/`（`RECONCILIATION_REVIEW.md`）：2026-11-02 殘留 RUNNING 工作（`job_runs.id=2065`，`daily_update`）的識別、8 個資料集、8,838 列逐列比對、實際寫入範圍、完整性查核 SQL 清單與可重現輸出；append-only 驗證（前後逐表列數與內容雜湊、語句記錄、資料庫拒絕修改）；readiness 真值表 9 種情況；指令列入口與重複執行；隔離與正式容器前後快照。
- 發現並處理（整合工作樹，PR #9 本身未改）：`reconcile.record` 重複執行不會被唯一鍵擋住（證據含查核時間），可能新增矛盾紀錄；改為一個工作只記一次，第二次明確拒絕，同時執行只成功一次。
- 誠實的發現：`job_runs` 沒有資料庫觸發器；「reconciliation 不改 job_runs」靠程式與測試，不是資料庫權限。
- 獨立 verifier `evidence/2026-11-07_reconciliation_review/verifier/verify_reconciliation_package.py`（重算 `rows_sha256`、重新產生 SQL 清單與差異、重讀沙箱證據、檢查隔離與正式容器）。
- 正式庫沒有任何改變（仍是 `0003`，沒有 `job_reconciliations`）；PIT 的程式與測試沒有改（438 passed，commit `96f0c06`）。
- 審查包 zip `data/reports/RECONCILIATION_review.zip` SHA-256 `21a99990…d41c8d`（證據 commit `0033776`）；整合矩陣五個獨立專案各 545 passed；獨立 verifier 全部通過（61 個成員，60 個與 git 逐位元相同）。

## [未發布] — 2026-11-07 — marker 的資料日期範圍、角色權限實測、研究登入模式（本機分支，風險未關閉）
- 狀態：PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護；研究 CLI 在未設定研究登入時僅有應用層（C3 未成立）。**C3 與資料庫端強制仍未成立；同程序不受信任策略仍不受保護。**
- `ResearchSession.raw_payload_marker(decision_at, since, as_of)`：與 `observed_payloads` 同一份契約（`data_date > since AND <= as_of`、白名單資料集／來源、`fetched_at <= decision_at`、200、解析成功）；`since`、`as_of` 必須是 `date` 且 `since < as_of`，缺漏／反轉／空／型別錯誤 fail closed（`observed_payloads` 同）。`records.data_version` 傳入真正的指紋窗口（含 400 天 lookback）與結束日。提案 `0005c` 同契約。
- `backend/ops/privilege_check.py`：每次建立全新、結束即銷毀的 compose 專案（一個 `postgres:16`），不使用 Alembic，原樣套用 `research_role.sql` 與 `0005c` 的 DDL，以 `aqt_research` 實連取證（`has_*_privilege`、實際 `permission denied`、函式回傳）。43 項全過。**只證明提案可行，不證明 C3。**
- 研究 CLI：無研究登入時一律標示「僅應用層、C3 未成立」（日誌、stderr、JSON `protection`）；設定了研究登入也標示 C3 未成立；`AQT_RESEARCH_REQUIRE_LOGIN=true` 時缺研究登入就拒絕執行。預設仍是開發回退。`.env.example` 與 `config.py` 記載；沒有改動任何正式環境設定。
- 新測試：`test_pit_window.py`、`test_research_login_modes.py`、`test_privilege_check_script.py`；整合：`test_integration_cli_entries.py` 增至 11 項。三種變異檢查。
- 整合（`E:/aqt-integ-pit2`）：步驟 7（PIT `28d7658`，2 個衝突）、修補 4、步驟 8（PIT `96f0c06`，無衝突）。
- 測試：PIT 438 passed、整合 525 passed，各以未設定／0／1／15／39 五個獨立專案執行，全部完整完成。先前的 deadlock、失敗與中斷證據全部保留。
- zip SHA-256 `87d15218…e77844`（建置 commit `8f0b6bf`）；獨立 verifier 全部通過（387 項 blob 相同，零 MISSING／EXTRA；權限證據、隔離與正式容器檢查通過）。verifier 又抓到我一個錯誤（測試檔副本結尾換行），已修正。

## [未發布] — 2026-11-07 — 時間截止必填、隔離測試（本機分支，風險未關閉）
- 狀態：PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護（應用層的時間截止已強制並有回歸測試）。**C3 與資料庫端強制仍未成立；同程序不受信任策略仍不受保護。**
- `ResearchSession.raw_payload_marker(decision_at)`：必填（時區感知）；只計入與 `observed_payloads` 相同的兩個法人資料集與來源、`fetched_at <= decision_at`、200、解析成功的 payload。以前是全表最大 id。
- `quality_view(known_at)`：無預設值，缺值／naive 拒絕；`data_fingerprint(..., decision_at=None)`（預設視窗結束日 18:00）與 `records.data_version` 帶 cutoff：視窗結束後才知道的旗標不再改變該視窗的資料版本（受影響的已存回測由 `run_validity` 標 `NEEDS_RERUN`）。`tests/test_backtest.py` 一個斷言因此改變。
- 提案 `0005c_research_api.py`：三個函式缺 cutoff 一律 `RAISE`；`raw_payload_marker(p_decision_at)` 只計入白名單資料集／來源與 `fetched_at <= decision_at` 的 payload。仍是提案，未套用。
- 新測試 `tests/test_pit_cutoffs.py`（22 項）：早／晚／修訂 payload 與旗標、每個研究呼叫點（spy 與 AST 掃描）、缺 cutoff／naive／非白名單 fail closed、提案函式本體在拋棄式測試庫的語意比對（只代表語意）；三種變異檢查。
- 整合（`E:/aqt-integ-pit2`）：併入更新後的 PIT（`8055ad6`）；整合修補 3 `847a445`——PR #8 的 `test_needs_rerun_and_revised_data_are_not_evidence` 配合 cut-off 語意。
- zip SHA-256 `a8a86d22…2b9835`（建置 commit `300e909`）；獨立 verifier 對它全部通過（303 項 blob 相同，零 MISSING／EXTRA；隔離與正式容器檢查通過）。verifier 又兩次抓到我漏列的成員，已修正。
- 隔離：每個種子、每個目標用自己的 compose 專案與測試資料庫容器；事故紀錄（共用測試資料庫 deadlock、我刪掉被污染輸出的疏失）與正式容器前後快照在 `isolation/`。
- 測試：PIT 401 passed、整合 484 passed，各以未設定／0／1／15／39 五個獨立專案執行。第一次整合矩陣失敗（保留於 `integ_attempt1_FAILED/`）；第二次中途被中斷一次，清理後補跑。

## [未發布] — 2026-11-07 — 資料庫角色 fail closed、CLI 入口直接測試（本機分支，風險未關閉）
- 狀態：PIT 防護未完成：資料庫角色與未測研究入口待處理。
- `backend/ops/research_role.sql`：研究角色對 `institutional_trades`、`margin_trades`、`valuations`、`raw_payloads`、`data_quality_issues` 完全沒有權限（移除對後兩張的 SELECT）。**套用它會讓現有研究命令 `permission denied`，因此不可套用**，直到資料庫端窄介面存在。
- 新增提案（未套用、不在 alembic 版本鏈）：`backend/alembic/proposed/0005c_research_api.py`（`research_api.observed_payloads`、`raw_payload_marker`、`quality_issues`，`SECURITY DEFINER`）與 `DB_SIDE_INTERFACE_PROPOSAL.md`。C3 僅在角色與資料庫端窄介面真正套用後才成立，現在不成立。
- 新測試：`tests/test_research_role_sql.py`（12 項，靜態）、`tests/test_cli_entry_rules.py`（7 項，每個指令必須分類；研究指令只用 `research_engine()`；PR #8／#9 指令在其模組出現前被固定為不存在）。
- 整合（`E:/aqt-integ-pit2`）：併入更新後的 PIT；整合修補 2 讓 `factor-study`、`research-registry` 把 session 包成 `ResearchSession`；整合專屬 `tests/test_integration_cli_entries.py` 7 項直接驅動 `cli.main`（factor-study、research-registry、reconcile-job）。
- 測試：PIT 379 passed、整合 462 passed，各以未設定／0／1／15／39 五個獨立程序（循序）執行。
- zip SHA-256 `416d673d…ba4eae`（建置 commit `1531564`）；獨立 verifier 對它全部通過（243 項 blob 相同，零 MISSING／EXTRA）。verifier 第一次執行就抓到我漏列的一個成員，已修正。

## [未發布] — 2026-11-07 — 整合可重查性：衝突審查與獨立 verifier（僅文件與驗證工具，沒有改程式、測試或整合 commit）
- 狀態：PIT 應用層防護已於暫時整合工作樹通過測試，等待獨立程式碼／衝突／證據審查；未部署、未套用 DB 角色、未完成程序隔離。
- 新增 `INTEGRATION_CONFLICT_REVIEW.md`：8 個手動衝突的三方 blob、採用邏輯、可能丟失的行為、對應測試，以及整合修補每一段的檔案／函式／行號／hunk 雜湊與補丁 SHA-256。
- 新增獨立唯讀 verifier `verifier/verify_review_package.py`：不讀既有 manifest，自行重算 zip 成員與 git blob 的 SHA-256，列出 MISSING／EXTRA，並從 git 重新產生補丁與衝突解法比對；完整輸出與「blob 相同」清單存於 `verifier_output/`。
- zip SHA-256 `07fe118d…10d6f7`（建置 commit `27596de`）；verifier 對它的檢查全部通過（204 項 blob 相同，無 MISSING／EXTRA）。
- 揭露：資料庫角色提案仍對 `raw_payloads`、`data_quality_issues` 授與 SELECT，這兩張表只受應用層保護；PR #8 的 `factor-study`、`research-registry` CLI 與 `reconcile-job` 分派沒有測試。

## [未發布] — 2026-11-07 — 新暫時整合與防回歸（本機分支，風險未關閉）
- 狀態：PIT 防護未完成：raw_payloads／quality provenance／同程序策略信任邊界待處理。
- `RESEARCH_FORBIDDEN_TABLES`（受限三表、`raw_payloads`、`data_quality_issues`）先於允許清單檢查：把名稱加回 `RESEARCH_READ_TABLES` 不會重新開洞。
- `observed_payloads` 回傳 `sha256`；`institutional_as_observed` 在內容與 sha256 不符時 fail closed。
- 新測試：禁止表優先（3 項）、observed-data 逐向量（來源、端點、版本時間、cutoff、內容雜湊；22:15 修訂值不到 17:45 決策，3 項）；`test_pit_provenance.py` 共 35 項；提交前做過三種變異檢查。
- 新暫時整合 `E:/aqt-integ-pit2`：PR #7 → PR #9 → PIT `b2f7b91` → PR #8，8 個手動衝突與補丁 SHA-256 記錄於 `INTEGRATION_PIT2.md`。PIT 360 passed、整合 436 passed，各以未設定／0／1／15／39 五個獨立程序執行。舊 401 項（舊 PIT）不適用。
- 程式 commit `b2f7b91`；review zip SHA-256 `240f851e…cc8c66`。

## [未發布] — 2026-11-06 — 處理獨立審查：raw_payloads 與 data_quality_issues 的研究讀取（本機分支，風險未關閉）
- 狀態：PIT 防護未完成：raw_payloads／quality provenance／同程序策略信任邊界待處理（前兩項已實作待再審）。
- `raw_payloads`、`data_quality_issues` 移出 `RESEARCH_READ_TABLES`；直接 select 一律被 `ResearchSession` 拒絕。
- 新增 `ResearchSession.observed_payloads`（只限兩個法人資料集與對應來源，`fetched_at` 截止在方法內）與 `raw_payload_marker`；`institutional_as_observed` 改用它。
- 新增 `quality_view(known_at)`：`dataset` 白名單加 `known_at`／`effective_at` 截止；受限資料導出的旗標與未宣告來源整類不可見；`universe`、`tradability`、`fingerprint` 改讀它（指紋因此不含受限導出旗標）。
- 硬限制與文件：不受信任策略不可在持有 Session 的同程序執行；最小獨立 runner 設計（未實作）。
- 測試：新增 `tests/test_pit_provenance.py` 29 項；PIT 354 passed，未設定／0／1／15／39 一致。暫時整合沒有重跑，舊 401 項不適用於本版。
- 程式 commit `ec1e43a`；review zip SHA-256 `24ce89a3…f51f12`。

## [未發布] — 2026-11-06 — 審查可追溯性文件（僅文件）
- 新增版本控制內的 `REVIEW_STATUS.md`（審查快照；本機 `data/reports/STATUS_FOR_CHATGPT.md` 是即時報告且被忽略）與 `INDEPENDENT_REVIEW_REQUEST.md`（精確 commit、zip SHA-256、待審聲明、不得接受的殘餘風險、驗證命令；不是核准）。
- `PIT_ZIP_MANIFEST_VERIFICATION.md` 補上 `E:/aqt-integ`（`tmp/integ-all` `d602d11`，10 個未提交修改）的基準與保留理由；撤回先前「移除工作樹」的建議。
- 下一步：等待獨立程式碼與證據審查；任何合併、migration、部署或刪除工作樹均需使用者另行核准。

## [未發布] — 2026-11-06 — PIT 整合前規劃與交接（僅文件，無程式與測試變更）
- 狀態：PIT 正常研究路徑已防護，等待獨立審查與未來安全整合（非 production 防護；威脅模型未解決部分保留）。
- 新增 `evidence/2026-11-05_institutional_pit/PIT_INTEGRATION_PLAN.md`（PR #7→#9→PIT→#8 順序、驗收、備份、migration、回退；不授權任何合併或部署）。
- 新增 `SOURCE_OF_TRUTH.md`（防護成立的三個條件 C1/C2/C3、三種威脅模型的保護／不保護範圍）。
- 新增 `PIT_ZIP_MANIFEST_VERIFICATION.md`：對 review zip（SHA-256 `6b9af1f8…bd6cb`，PIT commit `678b280`）純讀取驗證，71/71 相符。

## [未發布] — 2026-11-05 — 法人資料未來資料洩漏防護（本機分支 `claude/pit-institutional`，待審，**風險未關閉**）
- 查核：2026-11-02 同一交易日的法人資料在 17:45 與 22:15 不同（41 檔、145 個欄位值），`institutional_trades` 只留最新版，`available_at` 仍是 16:30。
- 法人、融資券、估值三張表不得用於回測、因子研究或選股，靜態測試固定這個限制。
- `institutional_as_observed`：只用 `raw_payloads.fetched_at` 重建決策當下實際收到的版本；沒有觀測就沒有資料。不需要 migration。
- 提案 migration 放在 `alembic/proposed/`，不在版本鏈內，不會被套用。
- 純技術面回測不受影響。
- 連線層守門 `research_guard`：回測、樣本外、Walk-forward、選股、`DataView` 讀取三張表時，不論查詢怎麼寫都拒絕，錯誤訊息標示 PIT revision-time 風險。
- 歷史缺版本一律不用，不以目前值或固定 16:30 填補。
- 新增風險驗收說明、正式解法設計、測試集合差異。
- 單一來源 `aqt/capability.py`：連線層預設拒絕三張表，未標記的程式也一樣；ingest、quality、integrity、API 改為明確持有 capability；研究入口內 capability 無效。
- 行為改變：`/api/stocks/{code}/institutional` 預設 403，`purpose=display` 才回傳並帶 `pit_warning`。
- AUDIT_ONLY：quality、integrity、reconcile、table audit 可在明確的稽核 context 讀取；`AuditOnly` 不透明載體不能進研究入口；稽核讀取記錄 PIT 風險。
- 查明 PIT + PR #9 整合的 6 項失敗：5 項是測試依賴雜湊種子，1 項是 `reconcile.py` 要接 capability（`INTEGRATION_FAILURES.md`）。
- `alembic/env.py` 不再停用既有 logger。
- 新增 `ROOT_CAUSE_AND_REPRODUCIBILITY.md`：五項 hash-seed 失敗的最小重現、根因（`ensure_securities` 用 set 決定 id 順序）、影響範圍與 seed 矩陣。
- 修正：新股票依 `(code, name, market)` 排序寫入，id 不再依 PYTHONHASHSEED。seed 測試改為在獨立程序呼叫真正的 `ensure_securities`；放回舊程式碼時兩項測試都失敗。
- `@audit_only` 函式在研究內一律拒絕（含只讀檔案的 `ledger_verify`）；`AuditRecord` 不能當參數交給研究入口，巢狀也算。
- 測試：PIT 225 passed；全部暫時整合 301 passed，未設定與種子 0、1、15、39 各一個獨立程序，結果與測試名單一致。
- **受控研究資料邊界**：研究只拿 `ResearchSession`（capability-aware repository）：只有 execute／scalars／scalar／get／add／add_all／flush；每個陳述看資料表物件，原生 SQL、受限資料集、不在研究允許清單的資料表一律拒絕；沒有連線、bind、commit、query。`@guarded`、`DataView`、`Backtester` 會把 Session 換掉。
- 研究邏輯的匯入圖碰不到 `aqt.db`、`aqt.config`、ingest、稽核模組、API；語法測試禁止驅動程式、環境變數、動態匯入、`eval`；`universe` 門檻改為程式常數；`observed.py` 改用純解析器。
- `research_engine()` 與 `AQT_RESEARCH_DATABASE_URL`：研究命令可用另一個登入；`backend/ops/research_role.sql` 是**沒有套用的**資料庫角色提案。
- `AuditRecord`／`AuditList` 在研究內不可複製或序列化；`ResearchSession` 拒絕帶稽核結果的參數與物件。
- `requirements.lock` 加上 sha256，Dockerfile 改用 `--require-hashes`；從零重建的 `pip freeze` 與測試環境逐行相同；把雜湊改錯時建置失敗。
- 威脅模型分兩種：防止正常程式碼誤用；對同一程序中有意繞過的程式碼無法隔離（`THREAT_MODEL_AND_BOUNDARY.md`）。
- 重新設計 guard：改由 SQLAlchemy 資料表物件辨識資料集（`Dataset`），不再比對 SQL 文字；研究內的原生 SQL 與無法分類的語句一律拒絕；`fingerprint.py`、`observed.py` 改為 SQLAlchemy 建構（指紋雜湊與舊版逐字相同，有等價測試）。
- 稽核收斂到受控服務 API：`@audit_only` 在研究內拒絕、只能回傳摘要（DataFrame、ORM 物件、Row、Result、Session、查詢句柄會 `TypeError`）、結果標記為 `AuditRecord`／`AuditList`；固定哪些模組可以持有哪個 capability。
- 依賴基準：`backend/requirements.lock`（已安裝版本，未升級）、Dockerfile 以 digest 釘住基底映像並用 `-c requirements.lock` 安裝；重建後 `pip freeze` 逐行相同。
- 測試：PIT 303 passed；暫時整合 379 passed；各以未設定與種子 0、1、15、39 五個獨立程序執行，結果與測試名單一致。
- 測試：PIT 325 passed、暫時整合 401 passed，各以未設定與種子 0、1、15、39 五個獨立程序執行，一致。
- 狀態：PIT 防護部分完成：正常研究路徑已無繞過入口，待獨立審查（對同一程序中惡意程式碼無法隔離；未整合至 PR #7／#8／#9 前不可宣稱正式防護）。

## [0.3.2] — 2026-11-04 — PHASE 2 第二輪審查修正（同分支 `claude/phase2-fixes`，PR #5 待審）
- #1 `blocked_securities()` 的 `known_at` 改為必填；決策用 T 18:00，開盤成交用 T+1 09:00，且只看當日生效的限制。修正前有 30 筆委託被當晚才公告的處置擋下（時間洩漏）。
- #2 migration 0005：`data_quality_issues.known_at/effective_at/detection_method`；`record_post_hoc_issue()`；只能新增的 `backtest_run_invalidations`；`run_validity()`；三欄納入資料指紋。
- #3 `PortfolioState.last_trading_day`；排程跨視窗延續；CARRY 視窗最後一天可決策；報告列出實際再平衡日。
- #4 `benchmark_comparable` 與 `markets`：含上櫃不與上市基準比較；撤回先前報告的相對基準解讀。
- 測試 138 passed；真實資料在正式庫的暫存複本驗證（正式庫維持 0003），17 筆回測紀錄寫入暫存庫。

## [0.3.1] — 2026-11-04 — PHASE 2 審查修正（分支 `claude/phase2-fixes`，待審；PR #4 不合併）
- PR #3 已合併：main `c799b88` → `7a89d6d`（PHASE 1 整合）。
- #1 成交量上限與滑價只用決策日以前的歷史均量／均值；成交日只讀開盤價與漲跌停。
- #2 `check_readiness()` fail closed：缺狀態、非明確 true、覆蓋不完整、品質未審都拒絕。
- #3 移除以事後資訊出場；無法交易持股凍結，並以 `usable_for_evaluation=false` 標示不可用。
- #4 `dividend_mode=TOTAL_RETURN_REINVEST`（唯一模式）；基準改為發行量加權股價報酬指數，價格指數只當參考、不可比較；寫入 `backtest_runs`。
- #5 Walk-forward 改為連續資金與持倉延續（`PortfolioState`、`terminal=CARRY/MARK`）。
- #6 `research/fingerprint.py`：按月逐列 sha256 manifest → `backtest_runs.data_manifest`／`data_version_hash`。
- #7 公司事件只在開盤前已公開時才套用；DataView 自行重建時點正確的還原價與指標。
- migration 0004（尚未發布、尚未套用）新增 dividend_mode、benchmark_index/kind、usable_for_evaluation、evaluation、data_manifest。
- 測試 128 passed；真實資料乾跑、樣本外、Walk-forward 已重跑（`evidence/2026-11-03_phase2/phase2_fix_dry_run_20261104T014143.json`）。

## [0.3.0] — 2026-11-03 — PHASE 2 技術面回測骨架（分支 `claude/phase2-backtest`，待驗收）
- 新增 `aqt/research/`：事件驅動日頻回測引擎、point-in-time DataView、台股成本模型、策略介面與範例（cash / 等權流動性基準 / 均線趨勢動能範例）、績效指標、時間切分、樣本外、Walk-forward、不可竄改紀錄。
- migration 0004：`backtest_runs`／`backtest_trades` 只能新增；新增 config、params_hash、data_version(_hash)、results_hash、engine_version、執行時間、免責聲明欄位。
- CLI：`backtest`、`evaluate --mode oos|walk-forward`；`python -m aqt.research.dry_run`（不寫紀錄）。
- 測試新增 16 項，全部 124 passed；真實資料乾跑（2024）三個策略兩次結果雜湊一致；technical_backtest_ready=false 時引擎拒絕執行。
- 限制：只做技術面（財報一律拒絕）；不做模擬交易、AI 決策、網站、實盤；回測結果不代表策略有效或可獲利。詳見 `docs/BACKTEST.md`。

## [0.2.1] — 2026-11-03 — PR #2 收尾
- G7 財報公告時間回補完成：15,374/15,374；54,729 筆可靠、618 筆查無公告時間（永久排除）。
- integrity 與 `/api/health` 改為分開呈現 `technical_backtest_ready`、`fundamental_backtest_ready`（不再有單一 backtest_ready）；狀態存於 `system_state.data_readiness`。
- 每日流程結束時同步分類已知品質問題（避免新日期出現未分類問題）。
- 最終驗證：測試 108 passed；integrity coverage COMPLETE、quality REVIEWED_WITH_EXCLUSIONS（未分類 0）、technical_backtest_ready=true、fundamental_backtest_ready=false；G13 抽驗 25/25 相符；健康檢查 27/28（MIS 盤後逾時）。

## [0.2.0] — 2026-11-03 — PHASE 1 驗收缺口修正（PR，待審；未進入 PHASE 2）
- **G4/G8** 新來源 `sources/corporate_events.py`：TPEx 除權息（exDailyQ）、上市/上櫃減資（TWTAUU / revivt）、上市/上櫃面額變更（TWTB8U / pvChgRslt）、上市 ETF 分割（TWTCAU）。還原因子＝參考價/前收，對所有事件一致；除權息日遇休市（颱風）套用到下一交易日。
- **G6** 新來源 `sources/restrictions.py` 與資料表 `trading_restrictions`：處置（區間）、變更交易/全額交割（每日）、分盤、管理股票、停止交易、暫停交易。`tradability.blocked_securities()` 由 `build_universe()` 呼叫；每日排程同步更新。
- **G7** `sources/mops_history.py`：MOPS 彙總損益表/資產負債表（各產業模板）＋證交所電子文件上傳時間；`financial_statements` 新增 `published_at`、`published_basis`、`pit_reliable`；`fundamentals.latest_statements_as_of()` 只回傳可靠公告時間且已公告者。
- **G13** `quality_review.py`：957 筆全數分類；未解釋者升為 ERROR 並阻擋回測 120 天；以個股月報表獨立抽驗。
- **integrity** 拆成「覆蓋完整度」「資料品質狀態」「backtest_ready」。
- migration 0003（`corporate_actions.action_type` 加長、`trading_restrictions`、財報公告欄位、品質分類欄位）；套用前做驗證備份 `pre_gap_fixes`。
- `Fetcher` 支援 POST（MOPS）；新增 CLI `review-quality`；`backfill-full` 新增 phases：corporate_events、restrictions、financials、financial_pubdates、quality_review。
- 測試 107 passed；A7 真實中斷續傳通過；健康檢查 28/28 OK。證據：`evidence/2026-11-02_gap_fixes/`。

## [0.1.5] — 2026-11-02 — 2019 起全量回補完成
- `backfill-full` 2019-01-01～2026-10-31：2026-11-01 20:00 → 11-02 10:47（台北），2,044 平日、94 個月全部 DONE、0 失敗、0 次安全警示；MOPS 歷史月營收 186 個市場月全部完成；技術指標 3,948,909 列。
- 完整性報告（`evidence/2026-11-01_local_deploy/integrity_post_full_backfill.md`）：Complete=True。daily_prices 4,014,475、institutional_trades 3,563,322、margin_trades 3,621,536、valuations 3,410,130、monthly_revenues 163,697、corporate_actions 8,788、raw_payloads 15,729；資料庫 5.3 GB、原始回應檔 479 MB。
- 品質檢查：`volume_without_close` 4,865（ERROR，當日不可交易，屬正確）、`move_exceeds_limit` 957（WARN，新增缺口 G13）。
- PHASE 1 仍為條件式驗收（G3–G13）；未進入 PHASE 2，等待使用者驗收。

## [0.1.4] — 2026-11-01 — 本機部署實際執行
- 安裝 Git 2.56、Docker Desktop 4.97（Engine 29.9.2）；本機資料夾接回 GitHub（分支 `claude/local-deploy-phase1`，基於 `claude/project-thread-fe2thb` d2e0123）。
- 修正 `.gitignore`：`data/` 會誤忽略 `backend/aqt/data/`，改為只忽略根目錄 `/data/`、`/backups/`；`log_event` 的 WARN 改用 `logging.warning`。
- 實際執行（證據 `evidence/2026-11-01_local_deploy/`）：測試 97 passed；健康檢查 28/28 OK；ISIN 證券主檔同步成功（上市 41,119、上櫃 13,723 筆，含 ISIN 碼）；`stop.ps1 -Remove` 後重建資料一致；`backup.ps1 -Verify` 與 `restore.ps1` 還原比對一致；smoke 回補 2019-01-02～01-11 完整（行情/法人/融資券/本益比/月營收 0 缺口）；pre_backfill 驗證備份（8.1 MB）與完整性基準報告後，啟動 2019-01-01～2026-10-31 全量回補（2,044 個平日）。
- PHASE 1 仍為條件式驗收；未進入 PHASE 2。

## [0.1.3] — 2026-10-31 — 本機持久化部署與 PHASE 1 收尾（條件式驗收）

### 1. 完成項目
- 長期主機決定為使用者 Windows 電腦（台灣家用 IP）。雲端資料庫不再視為正式資料。
- `docker-compose.yml`：專案名 `aqt`；PostgreSQL 用 external volume `aqt_pgdata`（`down -v` 也不會刪）；原始回應副本 `data/raw`、日誌 `data/logs`、報告 `data/reports`、備份 `backups` 綁定到專案資料夾；`backfill`（可續傳、`restart: on-failure`）與 `test`（tmpfs 拋棄式資料庫）兩個 profile。
- `scripts/`：`start.ps1`（首次自動產生 `.env` 隨機密碼、建立 volume、等 API 就緒）、`stop.ps1`、`backup.ps1`（pg_dump + sha256 + 筆數清單，`-Verify` 還原比對）、`restore.ps1`（sha256 檢查、先做安全備份、需 `-Force`）、`health.ps1`、`backfill.ps1`（smoke / start / status / stop / report / logs）、`test.ps1`。
- 新指令：`health-check`（逐端點傳輸層證據，不重試）、`backfill-full`（進度存 `system_state`、中斷續傳、被擋冷卻重試、ETA、MOPS 歷史月營收階段、分季重算指標）、`backfill-status`、`integrity-check`（JSON + Markdown）。
- 原始回應除 DB 外另存 `.gz` 檔（檔名含日期、raw_id、sha256 前 12 碼）；CLI 每個指令寫輪替日誌檔；`SIGTERM` 轉為 `SystemExit` 以保存進度。
- README 改寫為本機部署手冊；TASKS 列出 PHASE 1 條件式驗收與資料缺口 G1–G12；TEST_PLAN 新增本機驗收條件 A1–A8。

### 2. 實際執行證據（家用 IP，2026-10-31 13:55–13:58 台北）
- MOPS 歷史月營收 `mopsov.twse.com.tw/nas/t21/{sii,otc}/t21sc03_*`：2019-01、2021-06、2024-12、2026-09 上市/上櫃共 8 頁全部 HTTP 200、無「FOR SECURITY REASONS」，本專案解析器分別解析 889/918/988/997（上市）、748/780/859/867（上櫃）家；原始頁 gzip 與 `mops_probe.json`（sha256、延遲）存於 `evidence/2026-10-31_home_ip/`。
- 同一網路下 TWSE MI_INDEX/STOCK_DAY、T86 2019-01-02、MI_MARGN 2019-01-02、TPEx、OpenAPI 公司清單、ISIN 一覽表（9.8 MB）皆 HTTP 200。

### 3. 測試結果
- 新增 `tests/test_local_ops.py` 9 項；Python 與 PowerShell 檔案語法檢查通過。**本機尚無 Docker/PostgreSQL，完整測試尚未執行**（TEST_PLAN A1）。

### 4. 尚未完成 / 發現的問題
- 本機未安裝 Docker Desktop、WSL2、Git → 容器、回補、備份尚未實際執行；本次變更尚未 commit/push。
- 資料缺口見 TASKS.md「尚未解決的資料缺口」G1–G12。

### 5. 下一步
- 使用者安裝 Docker Desktop 後依 TASKS 下一步 6–7 執行；**不進入 PHASE 2，等待使用者驗收。**

## [0.1.2] — 2026-10-31 — PHASE 1 真實來源驗收

### 1. 完成項目
- `check-sources` 對真實官方端點執行；上市/上櫃每日行情、三大法人、融資融券、本益比、TWSE 除權息、休市日、公司清單、月營收、財報全部解析成功並逐欄人工比對。
- 修正：TPEx 日行情端點改為 `/afterTrading/otc`（舊 `dailyQ` 被導向錯誤頁）；TPEx 財報 OpenAPI 混用英文欄位（SecuritiesCompanyCode/Year/Season/Date）；ISIN 頁回「FOR SECURITY REASONS」時視為錯誤，改用 OpenAPI 公司清單備援（不會清掉既有 ISIN、不會把 ETF 判成下市）；HTTP 未解決的 3xx 改為可重試。
- TWSE 安全警示頁（307/200 + FOR SECURITY REASONS）一律視為被拒、不重試；同主機節流 3→5 秒；`backfill --only-missing` 只補尚未入庫的資料集，回補摘要列出 `missing`。
- 新增真實回應 fixtures（`tests/fixtures/real/`，只保留少數列）與 12 個測試；check-sources 加入 TPEx 財報、公司清單、歷史月營收。
- 實際寫入資料庫：證券主檔（上市 1099、上櫃 897 家公司）、2026 休市日、最新月營收與財報、2026-10-26～30 行情（上市約 1389、上櫃約 1018 檔/日）與指標。

### 2. 測試結果
- `pytest`：88 passed。

### 3. 尚未完成
- 2019 起完整回補在雲端 session 背景執行中，容器結束後資料不保留。
- 歷史月營收（mopsov.twse.com.tw 被擋）、MIS 盤中（502）、ISIN 一覽表（被擋）。

### 4. 發現的問題
- TWSE 防火牆對雲端 IP 間歇封鎖部分端點（法人、融資券、除權息的歷史日期最明顯）。
- TWSE 休市日 API 只回當年度；過去年度回安全警示頁。
- 真實資料有「有量無收盤價」（只有盤後定價成交）的情況，品質檢查會標記並排除當日交易。

### 5. 下一階段
- 長期主機部署與完整回補；PHASE 2 回測引擎。

## [0.1.1] — 2026-10-31 — 真實資料驗收嘗試（受阻）
- 在新雲端環境還原專案，測試基準 75 passed。
- `check-sources` 無法執行：6 個交易所網域仍被網路政策封鎖（見 TASKS.md 決策紀錄）。未產生任何資料，未修改解析器。
- GitHub 推送 403（Claude GitHub App 未安裝於 u0652067/-）。

## [0.1.0] — 2026-10-30 — PHASE 0 完成、PHASE 1 程式完成（待真實資料驗收）

### 1. 完成項目
- 專案骨架、規格文件（CLAUDE / PROJECT_SPEC / ARCHITECTURE / ROADMAP / TASKS / TEST_PLAN / CHANGELOG、docs/DATABASE、docs/DATA_SOURCES）。
- 完整 PostgreSQL schema（41 張表，PHASE 1–7 共用）與 2 個 Alembic migration；稽核觸發器：只能新增、雜湊鏈、策略版本不可改、委託理由不可改、原始回應不可改、模擬限定 CHECK。
- 資料來源與解析器：TWSE 行情/指數/法人/融資券/本益比/除權息/休市日、TPEx 行情/法人/融資券/本益比、ISIN 證券主檔、MOPS 月營收（最新＋歷史）與財報（最新一季）、TWSE MIS 延遲快照。
- 禮貌抓取（每主機 3 秒節流、重試、被封鎖不重試）與原始回應永久保存。
- Point-in-time `available_at` 規則；昨收、漲跌停、跳動點、手續費、證交稅規則。
- 技術指標（MA、KD、RSI、MACD、布林、ATR、量均、量比、區間高低）與還原權值。
- 資料品質檢查、安全模式、通知、可交易股票池（含排除原因）。
- 每日流程、歷史回補（依日期，處理倖存者偏差）、APScheduler 排程與重啟補跑。
- 唯讀 FastAPI、CLI、Dockerfile、docker-compose。

### 2. 實際測試結果
- `python -m pytest -q` → **75 passed**（PostgreSQL 16，本機）。
- `check-sources`（真實來源）→ 17 項全部 `SourceBlockedError: proxy refused connection (403)`：開發環境網路政策封鎖交易所網域，**不是程式錯誤，但也代表解析器尚未對真實回應驗證**。

### 3. 尚未完成
- 真實來源驗收與歷史回補（需可連線主機）。
- TPEx 除權息、櫃買指數、處置/全額交割名單、歷史財報與公布日、減資還原、官方下市日、FinMind 備援、Docker 實際建置。
- PHASE 2–7 全部。

### 4. 發現的問題（已修正）
- T86 欄位比對：`外陸資買進股數(不含外資自營商)` 本身含「自營商」，原本的排除條件會讓外資欄位全部變空值 → 改為不需排除的比對字串，並加測試。
- 回補時除權息資料先於行情寫入，還原因子沒有套用 → 回補結束後重新計算所有有除權息紀錄股票的還原因子，並加測試。
- RSI 參考值：StockCharts 範例四捨五入中間值，與精確值差約 0.07 → 測試改為精確值嚴格比對、範例值寬鬆比對。

### 5. 下一階段計畫
在可連線主機完成 PHASE 1 驗收 → PHASE 2（策略介面、回測引擎、成本模型、時間切分/樣本外/Walk-forward、績效統計、評分驗證）。
