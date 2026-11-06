# REVIEW_STATUS：審查快照（版本控制版）

- **這是 2026-11-07 第五輪的審查快照**。即時報告是本機的 `data/reports/STATUS_FOR_CHATGPT.md`（`data/` 被 `.gitignore` 忽略，可能與本快照不同）。兩者衝突時，以本快照與 `SOURCE_OF_TRUTH.md` 為準。

## 狀態
**PIT 防護未完成：資料庫角色與未測研究入口待處理。**
- 資料庫角色提案已改為對五張受限／衍生表完全沒有權限（靜態測試固定），但**套用它而沒有資料庫端窄介面會讓所有研究命令停擺**；資料庫端窄介面（`research_api`）只有提案。**C3 僅在兩者真正套用後才成立，現在不成立。**
- `factor-study`、`research-registry`、`reconcile-job` 已有直接入口測試（整合）；PIT 分支把它們固定為不存在，並對所有指令做分類。
- 這不是正式環境防護；未部署、未套用 DB 角色、未完成程序隔離。

## 精確版本
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `79860d30ba652b084664356ab4d20c19b663afcb` |
| zip 建置 commit | `15315647f4c5a1495ac90bde478f749ee6c47b9b`；其後只有 verifier 輸出與文件 |
| review zip | `data/reports/PIT_institutional_review.zip`，SHA-256 `416d673daaeeda78b016d10909569c4e81f1fbd4de749ba14d3cbbdd11ba4eae` |
| PIT 測試 | **379 passed**（未設定／0／1／15／39 各一次，名單一致，0 失敗、0 skip） |
| 暫時整合 | `E:/aqt-integ-pit2`（`tmp/integ-pit2`，HEAD `939c3be`）：**462 passed**（五個種子，名單一致）；PIT 有整合沒有：0；整合多 83 項 |
| 衝突審查／verifier | `INTEGRATION_CONFLICT_REVIEW.md`；`verifier/verify_review_package.py`；輸出 `verifier_output/`（全部檢查通過；243 項 blob 相同；零 MISSING、零 EXTRA） |
| 舊暫時整合 | `E:/aqt-integ`（`d602d11`，舊 PIT，401 項）：保留，不適用 |

## 未解決的威脅模型（保留）
- 資料庫角色與 `research_api` 函式只有提案；兩者都沒套用時，`raw_payloads`、`data_quality_issues` 只受應用層保護。
- 同一程序內有意繞過的程式碼：無法隔離（硬限制）；獨立 runner 是未授權的正式解法。
- quality 旗標整類排除而非逐筆判斷（缺來源欄位）。
- 整合修補（兩批）尚未成為任何 PR 的 commit；未重做沙箱演練與映像重建比對；用真實研究登入跑研究命令的路徑沒有驗證。
- 研究外的原生 SQL 不分類；正式環境沒有部署，正式庫仍為 0003。

## 凍結中
禁止推送、合併、migration、正式資料庫寫入、服務重啟、PHASE 3 以後功能，任何清理（含 `E:/aqt-integ`、`E:/aqt-integ-pit2`），以及 rehearsal2b、no-cache 映像重建、部署。

## 下一步
**等待獨立程式碼與證據再審；任何合併、migration、部署、套用資料庫角色／函式或刪除工作樹均需使用者另行核准。**
