# 正式環境上線手冊：PHASE 3～7（模擬交易、掃描、網站、自主學習、長期穩定）

這份手冊只描述步驟，**不會自動執行任何一步**。每一步都在您的電腦（`E:\自我成長股票分析`）上，由您或您授權的 Claude 執行。全程只有模擬交易，沒有券商連線。

## 0. 先決定的事（請一次核准或否決）

| # | 要核准的事 | 影響 | 可否還原 |
|---|---|---|---|
| A | 合併 PR #15（法人資料防護）與 PHASE 5～7 的 PR（`phase5` 分支推上去之後） | 只改程式碼 | 可以 revert |
| B | 正式資料庫從 0003 升到 0006（0004 → 0005 → 0005a → 0006） | 改資料表結構 | 只能用升級前的備份還原（有稽核紀錄後禁止 downgrade） |
| C | 刪除正式庫裡 63 筆重複的資料品質問題（選做） | 刪除資料列 | 只能用備份還原 |
| D | 開兩個模擬帳戶：機制測試帳戶，以及正式帳戶（沒有 WF_REVIEWED 策略時只觀望） | 新增模擬資料 | 帳戶可暫停，紀錄不可刪 |
| E | 設定 `AQT_ANTHROPIC_API_KEY` 與每日預算 `AQT_LLM_DAILY_BUDGET_USD`（預設 1 美元） | 每天呼叫 Claude 寫摘要與檢討，有費用 | 移除金鑰即停，改用程式產生的文字 |
| F | 啟動網站（只綁 127.0.0.1:3000）並設定 `AQT_API_WRITE_TOKEN` | 網站可開／停模擬帳戶、改設定 | 不設權杖就是唯讀 |

PHASE 3～7 **沒有新增 migration**（需要的資料表在 0001 就有了）。B 只是把 PHASE 2 時已規劃的 0004～0006 套上去。PR #15 帶的 `alembic/proposed/0005b`、`0005c` 放在 proposed 目錄，不會被套用。

## 1. 準備（不動資料庫）

1. `git fetch origin`，確認 main 已包含 A 的 PR，然後 `git checkout main`、`git pull`。
2. 建後端映像：`.\scripts\build-release.ps1`。印出的 `aqt-backend:main-<12 碼>` 填進 `.env` 的 `AQT_IMAGE`。
3. 建網站映像（目前沒有腳本，手動執行；會用 lockfile 安裝、基底映像固定 digest）：
   ```powershell
   $c = (git rev-parse origin/main).Substring(0,12)
   cmd /c "git archive --format=tar origin/main:frontend | docker build -t aqt-web:main-$c -"
   ```
   把 `aqt-web:main-<12 碼>` 填進 `.env` 的 `AQT_WEB_IMAGE`。
4. 依 E、F 的決定，填 `.env`：`AQT_ANTHROPIC_API_KEY`、`AQT_LLM_MODEL`（預設 `claude-opus-5-6`，需要 30 天資料保留）、`AQT_LLM_DAILY_BUDGET_USD`、`AQT_API_WRITE_TOKEN`（隨機長字串）。金鑰只放 `.env`，不要提交。

## 2. 升級資料庫（核准 B 才做）

時間：避開排程 07:40、17:45、18:10、18:30、19:30、22:15，以及週六 09:00。建議平日 09:00～16:00。

1. `docker compose stop api scheduler web`（資料庫保持執行；備份期間不能有寫入）。
2. `.\scripts\backup.ps1 -Verify -Label pre_0006`：產生備份，還原到暫存庫，逐表比對筆數。必須顯示驗證通過。
3. `.\scripts\migrate.ps1 -Status`：應顯示資料庫 0003、映像期望 0006。
4. `.\scripts\migrate.ps1 -Backup backups\<上一步的檔名> -IHaveApproval`。
5. 失敗時，服務會保持停止。照 `evidence/MIGRATION_PLAN_0004_0005.md` 用 `.\scripts\restore.ps1 -File <備份>` 還原，然後回報。
6. （核准 C 才做）清理重複品質問題：另寫一次性 SQL，先在備份還原的暫存庫上試跑並比對筆數。不包含在這份手冊裡。

## 3. 啟動與初始化

1. `.\scripts\start.ps1`：版本不符會拒絕啟動，並說明原因。
2. `docker compose run --rm api python -m aqt.cli integrity-check --start 2019-01-01 --end <今天>`：寫入 `data_readiness`。沒有這筆紀錄時，回測與每週研究循環會安全地失敗，不做任何事。
3. （核准 D 才做）開帳戶。可以從網站「設定」頁開，需要權杖；或用 API `POST /api/sim/accounts`。
   - 機制測試帳戶：`MECHANISM_TEST`，基準策略，所有頁面都標示「不是策略證據」。
   - 正式帳戶：`OFFICIAL`，沒有 WF_REVIEWED 以上的策略版本時，每天只記錄觀望。
4. （核准 F 才做）`docker compose --profile web up -d web`，然後開 http://127.0.0.1:3000 。

## 4. 每天自動發生的事（不需要人工）

| 時間（台北） | 工作 | 失敗時 |
|---|---|---|
| 07:40 | 證券主檔 | 隔天重試 |
| 17:45 | 每日行情與品質檢查 | 進安全模式（不開新倉）；22:15 補抓成功後解除 |
| 18:10 | 選股掃描 | 當天資料沒成功就等，22:15 補抓後自動補掃 |
| 18:30 | 模擬交易＋每日摘要＋每日檢討（週末、月底加週／月檢討） | 下一次執行時依序補跑，結果與沒出事時相同（PHASE 7 測試） |
| 19:30 | 基本面 | 隔天重試 |
| 22:15 | 晚到的資料（融資券）＋補掃描 | — |
| 週六 09:00 | 研究循環：檢驗一個提案 | 只寫研究紀錄，不改帳戶 |
| 每 15 分鐘 | heartbeat | — |

## 5. 連續 20 個交易日觀察清單（PHASE 7 驗收）

每天收盤後（或每週一次補看）：

1. `docker compose run --rm api python -m aqt.cli sim-audit`：必須是 `"ok": true`，結束碼 0。不是的話，停在這裡回報，不要修改資料。
2. 網站「總覽」：安全模式狀態、最新交易日、各帳戶的權益。
3. `job_runs`：當天每個工作都是 SUCCESS 或 SKIPPED，沒有停在 RUNNING。失敗的話，記下日期，看隔天是否自動補跑成功。
4. 沒有人工介入的日子才算一天：重開機、手動重跑、改資料，都要記下來，該天不算。
5. 20 個交易日都達標後，在 TASKS 勾選 PHASE 7，並附上這 20 天的 `sim-audit` 輸出。

## 6. 還原

- 程式出問題：把 `.env` 的 `AQT_IMAGE` 改回上一個映像，執行 `.\scripts\start.ps1`。前提是 schema 相容；不相容時會拒絕啟動。
- 資料庫出問題：只能用升級前的備份還原（`restore.ps1`）。升級後產生的模擬紀錄會遺失，所以要先另外備份一次再還原。
- 網站：`docker compose --profile web stop web`，不影響後端。
