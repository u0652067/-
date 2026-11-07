# REVIEW_STATUS：審查快照（版本控制版）

- **這是 2026-11-07 第六輪的審查快照**。即時報告是本機的 `data/reports/STATUS_FOR_CHATGPT.md`（`data/` 被 `.gitignore` 忽略，可能與本快照不同）。兩者衝突時，以本快照與 `SOURCE_OF_TRUTH.md` 為準。

## 狀態
**PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護（應用層的時間截止已強制並有回歸測試）。**
- **C3（資料庫角色）與資料庫端強制目前仍未成立；同程序不受信任策略仍不受保護。**
- 應用層的時間截止（marker、品質旗標、資料指紋）已強制並有回歸測試；提案的資料庫函式只固定了語意（在拋棄式測試庫比對），不代表資料庫已強制。
- 不是正式環境防護；未部署、未套用 DB 角色或函式、未完成程序隔離。

## 精確版本
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `9a086b3f7e45cd3ebece6a193bc815dfa4b05ccf` |
| zip 建置 commit | `300e909daeb426b3c1cc49f6711e28d4794ba550`；其後只有 verifier 輸出與文件 |
| review zip | `data/reports/PIT_institutional_review.zip`，SHA-256 `a8a86d22a30e457aa7fdd59e8d5b6e1a8506599bc460723863097f1f412b9835` |
| PIT 測試 | **401 passed**（未設定／0／1／15／39，各自獨立 compose 專案與測試資料庫；名單一致；0 失敗、0 skip） |
| 暫時整合 | `E:/aqt-integ-pit2`（HEAD `847a445`）：**484 passed**（五個獨立專案；名單一致；PIT 有整合沒有：0；整合多 83 項） |
| 隔離與事故 | `isolation/`：事故紀錄、正式容器前後快照（逐項相同）、最小重現（PIT 41、整合 48 passed） |
| 衝突審查／verifier | `INTEGRATION_CONFLICT_REVIEW.md`；`verifier/verify_review_package.py`；輸出 `verifier_output/`（全部通過；303 項 blob 相同；零 MISSING、零 EXTRA；隔離與正式容器檢查通過） |
| 舊暫時整合 | `E:/aqt-integ`（`d602d11`，舊 PIT）：保留，不適用 |

## 未解決的威脅模型（保留）
- 資料庫角色與 `research_api` 函式只有提案；套用角色而沒有函式會讓研究命令停擺。`raw_payloads`、`data_quality_issues` 目前只受應用層保護。
- 同一程序內有意繞過的程式碼：無法隔離（硬限制）；獨立 runner 是未授權的正式解法。
- quality 旗標整類排除，不是逐筆判斷；資料指紋改為在視窗最後決策時間截止（語意變更，請審查者接受）。
- 整合修補（三批）尚未成為任何 PR 的 commit；未重做沙箱演練與映像重建比對；用真實研究登入跑研究命令的路徑沒有驗證。
- 研究外的原生 SQL 不分類；正式環境沒有部署，正式庫仍為 0003。

## 凍結中
禁止推送、合併、migration、正式資料庫寫入、服務重啟、PHASE 3 以後功能，任何清理（含 `E:/aqt-integ`、`E:/aqt-integ-pit2`），以及 rehearsal2b、no-cache 映像重建、部署、套用資料庫角色或函式。

## 下一步
**等待獨立程式碼與證據再審；任何合併、migration、部署、套用資料庫角色／函式或刪除工作樹均需使用者另行核准。**
