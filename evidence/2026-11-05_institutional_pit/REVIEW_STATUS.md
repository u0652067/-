# REVIEW_STATUS：審查快照（版本控制版）

- **這是 2026-11-07 第三輪的審查快照**。即時報告是本機的 `data/reports/STATUS_FOR_CHATGPT.md`（`data/` 被 `.gitignore` 忽略，會隨工作更新，可能與本快照不同）。兩者衝突時，以本快照與 `SOURCE_OF_TRUTH.md` 為準。

## 狀態
**PIT 應用層防護已於暫時整合工作樹通過測試，等待獨立程式碼／衝突／證據審查；未部署、未套用 DB 角色、未完成程序隔離。**
前兩項已實作，並在新的暫時整合（PR #7 → #9 → PIT → #8）上重新驗證，等待再審；第三項維持文件化硬限制。這不是正式環境防護；`SOURCE_OF_TRUTH.md` 的 C2（映像／lockfile）、C3（資料庫角色）不成立。

## 精確版本
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `b2f7b9168fc287402412c6e24f8d2e3680d3632e` |
| zip 建置 commit | `27596ded3ed4aa5f554f95e88b2c229dcb13d425`；其後只有 verifier 輸出與文件 |
| review zip | `data/reports/PIT_institutional_review.zip`，SHA-256 `07fe118db27697023715170a1d919a9c7d1d875c4f4882da3f0a2ce74d10d6f7` |
| PIT 測試 | **360 passed**，未設定／0／1／15／39 各一次，名單一致，0 失敗、0 skip |
| 新暫時整合 | `E:/aqt-integ-pit2`（`tmp/integ-pit2`，HEAD `4d11b6e`）：PR #7 `972d9e7` → PR #9 `85f9457` → PIT `b2f7b91` → PR #8 `5c894ae`；**436 passed**，五個種子，名單一致；PIT 有整合沒有：0；整合多 76 項 |
| 衝突審查／verifier | `INTEGRATION_CONFLICT_REVIEW.md`；`verifier/verify_review_package.py`；輸出 `verifier_output/`（全部檢查通過，204 項 blob 相同，無 MISSING／EXTRA） |
| 舊暫時整合 | `E:/aqt-integ`（`d602d11`，舊 PIT，401 項）：保留，不適用於新版 |

## 未解決的威脅模型（保留）
- 資料庫角色提案仍對 `raw_payloads`、`data_quality_issues` 授與 SELECT：這兩張表只受應用層保護，C3 落實後也不涵蓋。
- PR #8 的 `factor-study`、`research-registry` CLI 與 `reconcile-job` 分派沒有測試。
- 同一程序內有意繞過的程式碼：無法隔離（`ResearchSession._session` 可取用；不受信任策略不可在同程序執行）。獨立 runner／資料庫角色是未授權的正式解法。
- 直接使用資料庫帳號：C3 未落實時完全不保護。
- quality 旗標整類排除而非逐筆判斷（缺來源欄位，提案未套用）。
- 研究外的原生 SQL 不分類。
- 整合修補尚未成為任何 PR 的 commit；整合只是本機暫時驗證；未重做沙箱演練與映像重建比對；正式環境沒有部署，正式庫仍為 0003。

## 凍結中
禁止推送、合併、migration、正式資料庫寫入、服務重啟、PHASE 3 以後功能，以及任何刪除／清理（含 `E:/aqt-integ`、`E:/aqt-integ-pit2`）。

## 下一步
**等待獨立程式碼與證據再審；任何合併、migration、部署或刪除工作樹均需使用者另行核准。**
