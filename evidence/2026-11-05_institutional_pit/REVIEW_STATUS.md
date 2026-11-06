# REVIEW_STATUS：審查快照（版本控制版）

- **這是 2026-11-06 第二輪的審查快照**。即時報告是本機的 `data/reports/STATUS_FOR_CHATGPT.md`（`data/` 被 `.gitignore` 忽略，會隨工作更新，可能與本快照不同）。兩者衝突時，以本快照與 `SOURCE_OF_TRUTH.md` 為準。

## 狀態
**PIT 防護未完成：raw_payloads／quality provenance／同程序策略信任邊界待處理。**
獨立審查指出的前兩項已實作並有直接測試，等待再審；第三項是硬限制（沒有隔離，只有文件、測試與設計）。這不是正式環境防護；`SOURCE_OF_TRUTH.md` 的 C2（映像／lockfile）、C3（資料庫角色）不成立。

## 精確版本
| 項目 | 值 |
|---|---|
| 分支 | `claude/pit-institutional`（只在本機，未推送；基於 main `cbd07ba`） |
| PIT 程式 commit | `ec1e43a814e01c120b358aa4ef2c241220e61414`（前一輪 `678b280` 已被取代） |
| 證據與文件 commit | `6cffbe9`（zip 建於此）；其後只有文件 |
| review zip | `data/reports/PIT_institutional_review.zip`，SHA-256 `24ce89a32c42b0d493e2520d596cf8748d5efcc302806d7fd661afb7f9c51f12` |
| 測試 | PIT 354 passed（含新增 29 項 `test_pit_provenance.py`），未設定／0／1／15／39 各一次，名單一致，0 失敗、0 skip |
| 暫時整合 | **本版沒有重跑**；舊的 401 項只適用於舊 PIT（`34e6721`），不能引用 |
| 暫時整合工作樹 | `E:/aqt-integ`（`d602d11`，10 個未提交修改），須保留 |

## 未解決的威脅模型（保留）
- 同一程序內有意繞過的程式碼：無法隔離（`ResearchSession._session` 可取用；不受信任策略不可在同程序執行）。
- 直接使用資料庫帳號：C3 未落實時完全不保護。
- quality 旗標整類排除而非逐筆判斷（缺來源欄位，提案未套用）。
- 研究外的原生 SQL 不分類。
- 修正尚未進入 PR #7、#8、#9；本版未重新整合；正式環境沒有部署；正式庫仍為 0003。

## 凍結中
禁止推送、合併、migration、正式資料庫寫入、服務重啟、PHASE 3 以後功能，以及任何刪除／清理（含 `E:/aqt-integ`）。

## 下一步
**等待獨立程式碼與證據再審；任何合併、migration、部署或刪除工作樹均需使用者另行核准。**
