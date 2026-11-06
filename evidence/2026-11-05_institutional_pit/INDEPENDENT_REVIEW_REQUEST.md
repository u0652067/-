# 獨立審查請求（第二輪）

**這份文件是審查請求，不是核准。** 它不授權推送、合併、migration、部署、服務重啟或刪除任何東西（含 `E:/aqt-integ`）。

**狀態：PIT 防護未完成：raw_payloads／quality provenance／同程序策略信任邊界待處理。** 第一、二項已實作，等待再審；第三項是硬限制，只有文件與測試，沒有隔離。

## 1. 審查對象
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| 程式 commit | `ec1e43a814e01c120b358aa4ef2c241220e61414`（只有這一個 commit 改程式與測試） |
| 證據與文件 commit | `6cffbe9`（威脅模型、SOURCE_OF_TRUTH、矩陣、五組 seed 輸出）；zip 建於此 commit。其後的 commit 只有文件 |
| 前一輪（已被取代）程式 | `678b2809b93db7cb5d7485a4ccbd5a0e294b1bc6` |
| review zip | `data/reports/PIT_institutional_review.zip` |
| zip SHA-256 | `24ce89a32c42b0d493e2520d596cf8748d5efcc302806d7fd661afb7f9c51f12` |
| 證據目錄 | `evidence/2026-11-05_institutional_pit/` |
| 舊暫時整合 | `E:/aqt-integ`（`tmp/integ-all`，`d602d11`）。**含舊 PIT 程式（`34e6721`），不適用於本版**；保留，不得清理 |

## 2. 這一輪針對的三個發現與做法
1. **`raw_payloads`**：移出 `RESEARCH_READ_TABLES`。唯一的門是 `ResearchSession.observed_payloads`（`twse_institutional`／`tpex_institutional`，來源 `twse`／`tpex` 比對，`fetched_at <= decision_at`、`200`、`OK`、每日最新版都在方法內套用；缺少或無時區的截止時間拒絕）與 `raw_payload_marker`（一個最大 id）。
2. **`data_quality_issues`**：移出允許清單。唯一的門是 `quality_view(known_at)`：`dataset` 白名單（`daily_prices`、`corporate_actions`、`trading_restrictions`、`market_indices`），給了決策時間就要 `known_at` 與 `effective_at` 都不晚於它。受限資料導出的旗標與未宣告來源整類不可見（資料表沒有來源欄位，所以不是逐筆判斷）。`universe`、`tradability`、`fingerprint` 改讀 view。
3. **同程序信任邊界**：`ResearchSession._session` 可被取用。列為硬限制：不受信任的策略不可在持有 Session 的同一程序執行。最小獨立 runner 設計在 `THREAT_MODEL_AND_BOUNDARY.md`，未實作。

## 3. 需要審查的安全聲明
- 研究直接 `select` `raw_payloads` 或 `data_quality_issues`，不論寫法（欄位、聚合、子查詢、CTE、union、join、`get`、寫入、手工建同名子查詢）都被拒絕。
- `observed_payloads` 不會回傳 `decision_at` 之後取得的版本，不會回傳其他資料集或其他來源。
- 修訂後才知道的 quality 旗標不影響較早決策的 universe、tradability；受限資料導出的旗標不進資料版本指紋。
- `ResearchSession` 的公開方法集合是固定的：新增方法就是新增門，測試會失敗。
- 文件對同程序、資料庫帳號、原生 SQL 的敘述沒有超出實作（請特別檢查有沒有誇大）。
- 指紋等價測試的唯一刻意差異：quality 資料表只含白名單來源，其他資料表仍與舊版逐字相同。

## 4. 不得接受的殘餘風險（請確認文件已誠實揭露，沒有被當成已解決）
- 同一程序內有意繞過的程式碼：未隔離（硬限制）。
- 直接資料庫帳號、`psql`、備份檔、`/data/raw`：資料庫角色只是提案（`backend/ops/research_role.sql`，未套用）。
- quality 旗標是整類排除，而非依來源版本判斷；合法的受限資料旗標也一起被排除。
- 允許清單內資料表的 `available_at` 過濾由 `DataView` 負責，`ResearchSession` 不檢查。
- 研究外的原生 SQL 不分類。
- 修正未進 PR #7、#8、#9；**本版沒有重新整合**，先前的 401 項只適用於舊版；正式環境沒有部署。

## 5. 審查者驗證的命令與預期結果
PowerShell，專案根目錄：
```powershell
git rev-parse ec1e43a                                   # 預期：ec1e43a814e01c120b358aa4ef2c241220e61414
git diff --stat ec1e43a~1 ec1e43a                       # 預期：只有 backend/aqt、backend/tests（含新檔 test_pit_provenance.py）
git diff --stat ec1e43a 6cffbe9                         # 預期：只有 evidence/
(Get-FileHash data\reports\PIT_institutional_review.zip).Hash   # 預期：24CE89A32C42B0D493E2520D596CF8748D5EFCC302806D7FD661AFB7F9C51F12
```
測試（需 Docker Desktop；拋棄式 `testdb` 容器，不碰正式庫）：
```powershell
cd backend
$env:AQT_IMAGE = "aqt-backend:test"
docker compose --profile test run --rm --build test python -m pytest -q
# 預期：354 passed，0 failed，0 skipped（約 4 分鐘）
docker compose --profile test run --rm -e PYTHONHASHSEED=15 test python -m pytest -q   # 另測 0、1、39；預期相同
docker compose --profile test run --rm test python -m pytest -q tests/test_pit_provenance.py
# 預期：29 passed
```
注意：`--build` 之後才會帶入測試檔；沒有 `--build` 的 `run` 用的是舊映像。
本機已執行的結果在 zip 的 `24_seed_runs_v4/pit/`：未設定／0／1／15／39 各 354 passed，測試名單一致。
變異檢查建議（審查者可自行做）：把 `"raw_payloads"` 或 `"data_quality_issues"` 加回 `RESEARCH_READ_TABLES`，預期 `test_raw_payloads_cannot_be_selected_directly_by_research` 與 `test_quality_issues_cannot_be_selected_directly_by_research` 失敗。我沒有在提交前做這個變異檢查。

## 6. 審查者不需要、也不應該做的事
推送、合併、套用 migration、連正式資料庫、重啟或重建正式容器、刪除 `E:/aqt-integ`。需要這些時請回到討論串，由使用者另行核准。
