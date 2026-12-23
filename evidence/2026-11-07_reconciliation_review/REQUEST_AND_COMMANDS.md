# 審查請求與重查命令（reconciliation 審查包）

**這份文件是審查請求，不是核准。** 它不授權推送、合併、migration、正式庫寫入（含 job 2065 的 reconciliation）、重啟、部署或清理。

| 項目 | 值 |
|---|---|
| zip | `data/reports/RECONCILIATION_review.zip`，SHA-256 `21a99990fb1975b044b5964941ef1d2a0952e22c8c0b4f4d6a4a6239e7d41c8d`（61 個成員；60 個與 git blob 逐位元相同，另 1 個是 `SHA256SUMS.txt`） |
| 審查分支證據 commit | `003377643ed2d651a944833e3c39ce700e878d0c`（`claude/pit-institutional`） |
| 整合工作樹 | `E:/aqt-integ-pit2`，分支 `tmp/integ-pit2`，commit `8e77d745dacfdf2152a1c6ef3cfd4107bdedd1f8`（程式碼最後變更在 `c178f3c`；`ff39d0e` 與 `8e77d745dacfdf2152a1c6ef3cfd4107bdedd1f8` 只有文件） |
| verifier | `evidence/2026-11-07_reconciliation_review/verifier/verify_reconciliation_package.py`；完整輸出 `evidence/2026-11-07_reconciliation_review/verifier_output/verifier_output.txt`（全部檢查通過） |
| 整合矩陣 | 五個種子（未設定／0／1／15／39），每個獨立 compose 專案與測試資料庫，每次 **545 passed**（`matrix/`） |

重跑 verifier（唯讀；乾淨程序；會用 `docker inspect` 唯讀查三個正式容器）：
```powershell
cd $env:SystemRoot\Temp
python -I -B E:\自我成長股票分析\evidence\2026-11-07_reconciliation_review\verifier\verify_reconciliation_package.py `
  --zip E:\自我成長股票分析\data\reports\RECONCILIATION_review.zip --repo E:\自我成長股票分析 `
  --integ-commit 8e77d745dacfdf2152a1c6ef3cfd4107bdedd1f8 --review-commit 003377643ed2d651a944833e3c39ce700e878d0c --integ E:\aqt-integ-pit2 `
  --prod-before E:\自我成長股票分析\evidence\2026-11-07_reconciliation_review\prod_containers_before.txt --expect-integ 545 --out $env:TEMP\v.txt
# 預期：SUMMARY: ALL CHECKS PASSED，結束碼 0
```
測試（每次用自己的 compose 專案名稱，跑完 `down`；不要用專案 `aqt`）：
```powershell
cd E:/aqt-integ-pit2/backend       # 需要 ..\.env（由 .env.example 複製）與 $env:POSTGRES_PASSWORD = "任意用完即丟的值"
docker compose -p myreview-recon --profile test run --rm --build test python -m pytest -q tests/test_reconciliation_review.py tests/test_reconciliation.py tests/test_db_audit.py tests/test_integration_cli_entries.py
docker compose -p myreview-recon --profile test down
# 預期：64 passed；全部測試 545 passed
```
審查者特別要看的：（1）`job_runs` 沒有資料庫觸發器（reconciliation 不改它靠的是程式與測試）；（2）一個工作只記一次、第一次若是 `DATA_INCOMPLETE` 沒有取代程序；（3）證據是 2026-11-05 對正式庫的唯讀輸出，本輪沒有再查；（4）整合修補不是 PR #9 的 commit。