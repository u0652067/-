# REVIEW_STATUS：審查快照（版本控制版）

- **這是 2026-11-07 第七輪的審查快照**。即時報告是本機的 `data/reports/STATUS_FOR_CHATGPT.md`（`data/` 被 `.gitignore` 忽略，可能與本快照不同）。兩者衝突時，以本快照與 `SOURCE_OF_TRUTH.md` 為準。

## 狀態
**PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護；研究 CLI 在未設定研究登入時僅有應用層（C3 未成立）。**
- **C3（資料庫角色）與資料庫端強制目前仍未成立；同程序不受信任策略仍不受保護。**
- 研究 CLI：沒設 `AQT_RESEARCH_DATABASE_URL` 時（預設）只有應用層保護，日誌／stderr／JSON 一律標示「C3 未成立」；`AQT_RESEARCH_REQUIRE_LOGIN=true` 時直接拒絕。設定了研究登入也標示 C3 未成立。
- 以 `aqt_research` 在拋棄式 PostgreSQL 取得的權限證據只證明提案可行；沒有套用到任何真實資料庫，應用程式沒有呼叫那些函式。
- 不是正式環境防護；未部署、未套用 DB 角色或函式、未完成程序隔離。

## 精確版本
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `96f0c066c60bb4619558301307798610de54cfef` |
| zip 建置 commit | `8f0b6bf3d881c08c83867f10249aa5ff710eb8ff`；其後只有 verifier 輸出與文件 |
| review zip | `data/reports/PIT_institutional_review.zip`，SHA-256 `87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844` |
| PIT 測試 | **438 passed**（未設定／0／1／15／39，各自獨立 compose 專案與測試資料庫；名單一致；0 失敗、0 skip；五次都完整完成） |
| 暫時整合 | `E:/aqt-integ-pit2`（HEAD `24b54d0`）：**525 passed**（五個獨立專案；名單一致；PIT 有整合沒有：0；整合多 87 項） |
| 權限驗證 | `isolation/privilege_check_output.txt`：43 項全過（拋棄式 PostgreSQL，不用 Alembic，以 `aqt_research` 實連）；**不證明 C3** |
| 隔離與事故 | `isolation/`：事故紀錄、正式容器前後快照（逐項相同）、最小重現；先前輪次的失敗與中斷輸出保留（`seed_runs_v6/`、`seed_runs_v7/`） |
| 衝突審查／verifier | `INTEGRATION_CONFLICT_REVIEW.md`；`verifier/verify_review_package.py`；輸出 `verifier_output/`（全部通過；387 項 blob 相同；零 MISSING、零 EXTRA；權限證據、隔離與正式容器檢查通過） |
| 舊暫時整合 | `E:/aqt-integ`（`d602d11`，舊 PIT）：保留，不適用 |

## 未解決的威脅模型（保留）
- 資料庫角色與 `research_api` 函式只有提案；套用角色而沒有函式會讓研究命令停擺。`raw_payloads`、`data_quality_issues` 目前只受應用層保護。
- 預設下研究指令只有應用層保護（開發回退）。
- 同一程序內有意繞過的程式碼：無法隔離（硬限制）；獨立 runner 是未授權的正式解法。
- quality 旗標整類排除，不是逐筆判斷；資料指紋在視窗最後決策時間截止（語意變更，請審查者接受）。
- 整合修補（四批）尚未成為任何 PR 的 commit；未重做沙箱演練與映像重建比對；用真實研究登入跑研究命令的路徑沒有驗證。
- 研究外的原生 SQL 不分類；正式環境沒有部署，正式庫仍為 0003。

## 凍結中
禁止推送、合併、migration、正式資料庫寫入、服務重啟、PHASE 3 以後功能，任何清理（含 `E:/aqt-integ`、`E:/aqt-integ-pit2`），以及 rehearsal2b、no-cache 映像重建、部署、套用資料庫角色或函式。

## 下一步
**等待獨立程式碼與證據再審；任何合併、migration、部署、套用資料庫角色／函式或刪除工作樹均需使用者另行核准。**

## 另見：reconciliation 審查包（2026-11-07）
PIT 不再擴大。最高優先事項是 2026-11-02 殘留 RUNNING 工作（job 2065）的 reconciliation 與 readiness：`evidence/2026-11-07_reconciliation_review/REVIEW_STATUS.md`。PIT 的程式與測試沒有改（438 passed）。
