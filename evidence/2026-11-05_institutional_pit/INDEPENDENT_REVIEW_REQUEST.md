# 獨立審查請求（第三輪）

**這份文件是審查請求，不是核准。** 它不授權推送、合併、migration、部署、服務重啟或刪除任何東西（含 `E:/aqt-integ`、`E:/aqt-integ-pit2`）。

**狀態：PIT 應用層防護已於暫時整合工作樹通過測試，等待獨立程式碼／衝突／證據審查；未部署、未套用 DB 角色、未完成程序隔離。** 前兩項已實作並在新的暫時整合上重新驗證，等待再審；第三項維持文件化硬限制。

## 1. 審查對象
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `b2f7b9168fc287402412c6e24f8d2e3680d3632e`（前面的 `ec1e43a` 已被取代；`ec1e43a` 到 `b2f7b91` 之間只有文件 commit 與 `b2f7b91` 本身） |
| 證據 commit | `cc9dc15`（zip 建於此）；其後只有文件 |
| review zip | `data/reports/PIT_institutional_review.zip` |
| zip SHA-256 | `240f851ef861998325d0b37791b7a32fe97bbef1c4bdaa7f508faf5706cc8c66` |
| 新的暫時整合 | `E:/aqt-integ-pit2`，分支 `tmp/integ-pit2`，HEAD `4d11b6e6fd1818156fef1532ec6b3166dada0387`；順序 PR #7 `972d9e7` → PR #9 `85f9457` → PIT `b2f7b91` → PR #8 `5c894ae`；細節與 8 個手動衝突見 `INTEGRATION_PIT2.md` |
| 舊暫時整合 | `E:/aqt-integ`（`d602d11`，舊 PIT，401 項）：保留不動，**不適用於新版** |

## 2. 需要審查的安全聲明
- 研究直接 `select` `raw_payloads` 或 `data_quality_issues`，不論寫法都被拒絕；**即使把名稱加回 `RESEARCH_READ_TABLES` 也一樣**（`RESEARCH_FORBIDDEN_TABLES` 先於允許清單檢查）。
- 只有 `ResearchSession.observed_payloads` 能讀 `raw_payloads`：限 `twse_institutional`／`tpex_institutional` 與對應來源，`fetched_at <= decision_at` 在方法內套用；22:15 的修訂值不會進入 17:45 的決策（來源、端點、版本時間、cutoff、內容雜湊都有測試）；儲存內容與 sha256 不符時 fail closed。
- 只有 `quality_view(known_at)` 能讀品質事件：`dataset` 白名單加 `known_at`／`effective_at` 截止；受限資料導出的旗標與未宣告來源整類不可見。
- `ResearchSession` 公開方法集合固定。
- 整合：PIT 360 passed、整合 436 passed，各五個獨立程序（未設定／0／1／15／39），名單一致；PIT 有而整合沒有的測試為 0。
- 文件對同程序、資料庫帳號、原生 SQL、整合範圍的敘述沒有超出實作。

## 3. 不得接受的殘餘風險（請確認文件已誠實揭露，沒有被當成已解決）
- 同一程序內有意繞過的程式碼：未隔離（硬限制；`_session` 不是安全隔離）。獨立 runner 與資料庫角色只列為**未授權**的正式解法。
- 直接資料庫帳號、`psql`、備份檔、`/data/raw`：角色只是提案（`backend/ops/research_role.sql`，未套用）。
- quality 旗標是整類排除，不是逐筆判斷（缺來源欄位，提案未套用）。
- 允許清單內資料表的 `available_at` 過濾由 `DataView` 負責，`ResearchSession` 不檢查。
- 研究外的原生 SQL 不分類。
- 整合修補（補丁 SHA-256 `9c83bcc7a1a4663a0049cc57f932113641e9b4e2759c7c24b53f84de199a3324`）尚未成為任何 PR 的 commit；整合只是本機暫時驗證，**沒有**重做 `rehearsal2b` 沙箱演練與 `--no-cache` 映像重建比對；正式環境沒有部署。

## 4. 審查者驗證的命令與預期結果
PowerShell，專案根目錄：
```powershell
git rev-parse b2f7b91                                   # 預期：b2f7b9168fc287402412c6e24f8d2e3680d3632e
git diff --stat ec1e43a b2f7b91 -- backend              # 預期：capability.py、observed.py、test_pit_provenance.py
git diff --stat b2f7b91 cc9dc15 -- backend              # 預期：沒有輸出（之後只有文件）
(Get-FileHash data\reports\PIT_institutional_review.zip).Hash   # 預期：240F851EF861998325D0B37791B7A32FE97BBEF1C4BDAA7F508FAF5706CC8C66
git -C E:/aqt-integ-pit2 rev-parse HEAD                 # 預期：4d11b6e6fd1818156fef1532ec6b3166dada0387
git -C E:/aqt-integ rev-parse HEAD                      # 預期：d602d11dcbb431eeb28861d82169e741a7830140（舊整合沒動）
```
測試（需 Docker Desktop；拋棄式 `testdb` 容器，不碰正式庫）：
```powershell
cd backend
$env:AQT_IMAGE = "aqt-backend:test"
docker compose --profile test run --rm --build test python -m pytest -q
# 預期：360 passed，0 failed，0 skipped（約 5 分鐘）
docker compose --profile test run --rm -e PYTHONHASHSEED=15 test python -m pytest -q   # 另測 0、1、39；預期相同
cd E:/aqt-integ-pit2/backend                            # 需要 ..\.env（由 .env.example 複製）與 $env:POSTGRES_PASSWORD = "任意用完即丟的值"
docker compose --profile test run --rm --build test python -m pytest -q
# 預期：436 passed，0 failed，0 skipped（約 8 分鐘）；同樣可換 seed
```
注意：`--build` 之後才會帶入測試檔。
本機已執行的完整輸出在 zip 的 `24_seed_runs_v5/`（`pit/` 與 `integ/` 各五組）。
變異檢查（我提交前做過；審查者可重做）：把 `"raw_payloads"`、`"data_quality_issues"` 加回 `RESEARCH_READ_TABLES` 並拿掉 `_check` 裡的禁止檢查；或拿掉 `observed_payloads` 的 `fetched_at <= decision_at`；或拿掉 `quality_view` 的 `dataset` 條件。預期各有測試失敗。

## 5. 審查者不需要、也不應該做的事
推送、合併、套用 migration、連正式資料庫、重啟或重建正式容器、刪除任何工作樹。需要這些時請回到討論串，由使用者另行核准。
