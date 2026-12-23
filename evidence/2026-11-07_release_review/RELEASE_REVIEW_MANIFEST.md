# RELEASE_REVIEW_MANIFEST — 待審單位、依賴與 gate（2026-11-07）

機器可讀版本：`RELEASE_REVIEW_MANIFEST.json`（SHA-256 `d6394a140f2cd7ebc179ead9c10c9da1f40ab131ccae97f18efd004196c22ca5`）。
**維持凍結：沒有推送、合併、套用 migration／提案 SQL、寫正式資料庫、重建或重啟服務、部署、清理工作樹。** 這份文件只整理既有成果，沒有新功能、沒有改程式或資料庫；任何 gate 都**尚未**被核准。
`origin/main` = `cbd07ba6773285cfe12cc49aa014f157542da988`（含 PR #6）；正式庫 schema 為 0003（來自部署紀錄，本輪沒有查詢）。

## 1. 待審單位（精確 commit 與完整 diff 雜湊）
遠端 PR head 以 `git ls-remote origin refs/pull/N/head` 取得，與本機分支**不同**：本機 `claude/deploy-safety` 多 1 個、`claude/job-reconciliation` 多 5 個**尚未推送**的 commit，它們不在任何 PR 裡。
`diff SHA-256` = 該單位 `git diff --binary <base> <head>` 輸出的 SHA-256（CRLF 不轉換）。

| 單位 | branch（遠端 ref） | HEAD | base（origin/main） | commits | 完整 diff SHA-256 | 測試（命令見 JSON） | 依賴 | 可獨立審查 |
|---|---|---|---|---:|---|---|---|---|
| **PR7** (PR #7) | `claude/deploy-safety` (`refs/pull/7/head`) | `7c1a2dba7902e51ba2e9bea0304e32a87993df94` | `cbd07ba6773285cfe12cc49aa014f157542da988` | 6 | `ca18cdeb8a0d81c76b38bf3aa96739dc38d7d127dc19e3a7b5db4ca9fb139fb7` | 153 passed, 1 warning in 124.11s (0:02:04)（本輪在隔離專案實跑；`unit_tests/pr7_pytest.txt`） | 無 | 是 |
| **PR9** (PR #9) | `claude/job-reconciliation` (`refs/pull/9/head`) | `c5045f65047916e384f2151ba9df27f3ea67f233` | `cbd07ba6773285cfe12cc49aa014f157542da988` | 13 | `1303f2fa2be7d63e16b29d80a16f68e8638038133fb5367c2946c63246fe8c2f` | 165 passed, 1 warning in 125.94s (0:02:05)（本輪在隔離專案實跑；`unit_tests/pr9_pytest.txt`） | PR7 | 否：the branch contains PR #7; its diff against main therefore i |
| **PR8** (PR #8) | `claude/phase2-research` (`refs/pull/8/head`) | `5c894ae386aea8cd6c9e5cfb64c49541dea1e928` | `cbd07ba6773285cfe12cc49aa014f157542da988` | 4 | `fe7e231b133c32baa69eecbc453abf7fc45f5f876a4bf5f2522ffee039b41a78` | 154 passed, 1 warning in 229.76s (0:03:49)（本輪在隔離專案實跑；`unit_tests/pr8_pytest.txt`） | 無 | 是 |
| **U7_LOCAL**（尚未推送） | `claude/deploy-safety (local only)` | `972d9e7c745bee4254f2dbeb4dc7407963b55e93` | `7c1a2dba7902e51ba2e9bea0304e32a87993df94`（= 遠端 PR head） | 1 | `b841168993a49288f4477c6110fdfc1356f02b74e02fc8fc1ec6410ed5046531` | 未在本輪執行 | PR7 | 是 |
| **U9_LOCAL**（尚未推送） | `claude/job-reconciliation (local only)` | `85f9457ca8d104e027160b640c58270a36bbd6fa` | `c5045f65047916e384f2151ba9df27f3ea67f233`（= 遠端 PR head） | 5 | `940f15570e33258f46bd53a0829683811c42f527c57a36c51586d54ce0f56303` | 未在本輪執行 | PR9, U7_LOCAL | 否 |
| **PIT**（尚未推送、不是 PR） | `claude/pit-institutional (local only, never pushed)` | 分支 `a087ab244687b0b145ced83b3e425dfc72664e23`；程式 commit `96f0c066c60bb4619558301307798610de54cfef` | `cbd07ba6773285cfe12cc49aa014f157542da988` | 54 | 程式 `681bd383e021b118b58c16969fd28ce983342607f5d4f9f1d3b1fd014ee6b2a1`；分支（含證據）`97c93d425b608edb03ac4dbcc1cf895531600ddc2eab2f661fdbe6074e82702a` | 438 passed (five seeds, five isolated projects)（先前矩陣；本輪未重跑） | 無 | 是（與 PR 合併會有 8 個手動衝突） |
| **INT**（整合樹，尚未推送、不是 PR commit） | `tmp/integ-pit2 (local worktree E:/aqt-integ-pit2; never pushed)` | `7889bbd2f52bef36ee13c82f2bfc4b2665d6e78e` | `cbd07ba6773285cfe12cc49aa014f157542da988` | — | 全部 `b79670588d924e1cf6e77e41243332aa50ef5cbd720eed4160531fd4c8ee98ec`；僅整合補丁 `ff04d8e1ecdb319363fe5d64b58236f95267dd6f29619af2c34462d4d3a99cf1` | 608 passed, 0 skipped, five seeds in five isolated compose projects (matrix evidence in the baseline package, verified by its verifier) | PR7、PR9、PIT、PR8、U7_LOCAL、U9_LOCAL | **否** |

**本輪對 PR #7／#8／#9 的測試**：各自對遠端 head 做乾淨的 `git archive` 匯出（空 `.env`、不含任何機密），在各自的隔離 compose 專案跑完整測試（單一 seed，**不是**五 seed 矩陣），每個專案 `down` 後 0 個容器殘留，沒有使用 `aqt-testdb-1`、專案 `aqt` 或正式資料庫。輸出與雜湊在 `unit_tests/`；摘要：
```
pr7 : 153 passed, 1 warning in 124.11s (0:02:04) | db=aqtiso-rel-pr7-testdb-1 id=a50f536d796f | left=0
pr8 : 154 passed, 1 warning in 229.76s (0:03:49) | db=aqtiso-rel-pr8-testdb-1 id=4cd334ec59e0 | left=0
pr9 : 165 passed, 1 warning in 125.94s (0:02:05) | db=aqtiso-rel-pr9-testdb-1 id=aafa88a85a8a | left=0

[exited with code 0]
```
PR #9 branch 包含 PR #7（`7c1a2db` 是 `c5045f6` 的祖先），所以 PR #9 的完整 diff 含 PR #7；它自己新增的部分是對 PR #7 head 的 diff，SHA-256 `83bbc106f01ebc050b0ab0ae47a2fd688d2e25c4d737eba2769042e0913b97ee`。

## 2. 依賴矩陣（○ = 必須先有；列依賴欄）
| 單位 | PR7 | PR9 | PR8 | PIT | U7_LOCAL | U9_LOCAL |
|---|:--:|:--:|:--:|:--:|:--:|:--:|
| PR7 | — |  |  |  |  |  |
| PR9 | ○（已包含在其分支內） | — |  |  |  |  |
| PR8 |  |  | — |  |  |  |
| PIT |  |  |  | — |  |  |
| U7_LOCAL | ○ |  |  |  | — |  |
| U9_LOCAL | ○ | ○ |  |  | ○ | — |
| INT | ○ | ○ | ○ | ○ | ○ | ○ |

衝突提醒：PR #8 的 `0006` 的 `down_revision` 是 `0005`，與 PR #9 的 `0005a` 衝突（整合樹以修補 1 改成 `0005a`，不屬於任何 PR）；PIT 與 PR #7／#8／#9 合併有 8 個手動衝突（`evidence/2026-11-05_institutional_pit/INTEGRATION_PIT2.md`，含補丁 SHA-256）。

## 3. 尚未成為任何 PR commit 的內容（整合樹獨有）
整合樹 `tmp/integ-pit2`（`7889bbd2f52bef36ee13c82f2bfc4b2665d6e78e`）包含 PR7、PR9、PR8、PIT 程式 commit 以及兩個本機尚未推送的 commit（`contains` 皆為 true）。**只存在於整合樹**的非合併 commit（共 10 個；手動衝突解決在 6 個合併 commit 內，雜湊記在 INTEGRATION_PIT2.md）：

| # | commit | 主旨 |
|---|---|---|
| 1 | `4d11b6e` | tmp integ-pit2 fix-ups: 0006 down_revision 0005a, @audit_only on reconcile/table_audit, @guarded on run_study, test data, integrat |
| 2 | `939c3be` | tmp integ-pit2 fix-up 2: factor-study and research-registry hand research code a ResearchSession; CLI entry classification for PR  |
| 3 | `847a445` | tmp integ-pit2 fix-up 3: PR #8 test_needs_rerun_and_revised_data_are_not_evidence follows the PIT cut-off semantics (a flag learne |
| 4 | `067a3e6` | tmp integ-pit2 fix-up 4: factor-study and research-registry open their engine with the shared helper (protection label, production |
| 5 | `46d12e0` | tmp integ-pit2 fix-up 5: a job is reconciled once (second record refused, race-safe, explicit CLI refusal); reconciliation review  |
| 6 | `c178f3c` | tmp integ-pit2 fix-up 5b: record() is an audit service too (refused inside research before it reads anything) |
| 7 | `ff39d0e` | tmp integ-pit2: deployment plan section 7 follows the reconciliation review (once per job, what the database protects, truth table |
| 8 | `8e77d74` | tmp integ-pit2: tasks and changelog for the reconciliation review (documents only) |
| 9 | `cf9aa65` | tmp integ-pit2 fix-up 6: job_runs tamper detection (canonical job-run snapshot + SHA-256 in the reconciliation evidence, recompute |
| 10 | `7889bbd` | tmp integ-pit2 fix-up 7: immutable external baseline for stuck jobs (job 2065 manifest pinned in code); record refuses without it  |

這些補丁含：一個工作只記一次（`record` 重複拒絕）、`@audit_only` 接線、snapshot（`job_snapshot.py`）、不可變外部 baseline（`job_baseline.py`、job 2065 manifest）、`reconcile-job --baseline` 指令列、`0006` 改接 `0005a`。**不得宣稱任何既有 PR（#7、#8、#9）已包含它們；整合樹的成功不是任一 PR 的成功。**
整合樹測試：五個種子各 608 passed、0 skipped（`evidence/2026-11-07_job_baseline_review/`，verifier 全部通過）。

## 4. Gate 清單（每一項都需要人類另行決定；現在全部是「未決定」）
| Gate | 要決定的事 | 前置條件 | 目前阻礙 | 相關材料 |
|---|---|---|---|---|
| G1 | 合併 PR #7（部署安全） | 審查 PR #7 diff；注意本機多 1 個未推送 commit | 未審查／未授權 | U7；`PR7_deploy_safety_review.zip` |
| G2 | 合併 PR #9（reconciliation，0005a） | G1；決定是否先把整合補丁（一個工作只記一次、snapshot、baseline）併進 PR #9 | PR #9 單獨**沒有** snapshot／baseline／一次性保護；本機多 5 個未推送 commit | U9、U9_LOCAL、INT |
| G3 | 合併 PR #8（研究層，0006） | 決定 `0006` 的 `down_revision`（`0005` 或 `0005a`） | 與 PR #9 migration 鏈衝突 | U8；`PR8_phase2_research_review.zip` |
| G4 | 採用 PIT 分支（需先推送成 PR） | 審查 PIT 程式 commit；處理 8 個手動衝突 | 未推送；C3 未成立 | PIT；`PIT_institutional_review.zip` |
| G5 | 把整合補丁 1–7 變成 PR commit | G1–G4 的順序決定 | 現在不是任何 PR commit | INT |
| G6 | 對正式庫套用 `0004`、`0005` | G1；備份與還原驗證；避開 07:40／17:45／19:30／22:15；核准映像 | 未授權 | `MIGRATION_PLAN_0004_0005.md`；MIGRATION_DECISION_TABLE.md |
| G7 | 對正式庫套用 `0005a` | G2、G6 | 未授權 | 同上 |
| G8 | 對正式庫套用 `0006` | G3、G7（或決定的鏈） | 未授權 | 同上 |
| G9 | job 2065 的正式 `reconcile-job --record` | **JOB_2065_APPROVAL_CHECKLIST.md 全部指紋由核准者確認**；G6、G7；核准的映像含 baseline 釘住值 | 未授權 | JOB_2065_APPROVAL_CHECKLIST.md |
| G10 | 套用 `job_runs` 鎖定／事件帳本提案 SQL | 另行設計成 Alembic revision、備份、窗口 | 只是提案 | `JOB_RUNS_DB_PROTECTION_PROPOSAL.md` |
| G11 | 建立資料庫角色分離（C3）／套用 `0005b`／`0005c` | 角色、密碼管理、連線切換 | 只是提案 | PIT 文件 |

## 5. 這份 manifest 不證明的事
不證明任何 PR 可合併；不證明整合樹可部署；不證明策略有效或可獲利（沒有任何策略被這些審查認可）；不證明 C3；`job_runs` 仍沒有資料庫保護；job 2065 **不得視為已驗收**。

## 6. 各 PR 的 source review package（乾淨 `git archive`、可重算 diff、成員清單、原始測試輸出、獨立 verifier）

| PR | zip | zip SHA-256 | remote head | review base | diff SHA-256 | 測試（原始輸出在 zip 內） |
|---|---|---|---|---|---|---|
| PR7 | `data/reports/PR7_source_review.zip` | `fd9bc3f09858ea0321b77901c76404b317a34f3518847ad828ff130369be52bf` | `7c1a2dba7902e51ba2e9bea0304e32a87993df94` | `cbd07ba6773285cfe12cc49aa014f157542da988` | `ca18cdeb8a0d81c76b38bf3aa96739dc38d7d127dc19e3a7b5db4ca9fb139fb7` | 153 passed, 1 warning in 124.11s (0:02:04) |
| PR8 | `data/reports/PR8_source_review.zip` | `e42ba01080508305b976b4825c4fbf036c86b7169d903845327d9aa56bd5adf0` | `5c894ae386aea8cd6c9e5cfb64c49541dea1e928` | `cbd07ba6773285cfe12cc49aa014f157542da988` | `fe7e231b133c32baa69eecbc453abf7fc45f5f876a4bf5f2522ffee039b41a78` | 154 passed, 1 warning in 229.76s (0:03:49) |
| PR9 | `data/reports/PR9_source_review.zip` | `6ec27508628d6300c89bbae9a3d2df34e0efb8b9a89425dd2b951a0b3b8792e8` | `c5045f65047916e384f2151ba9df27f3ea67f233` | `7c1a2dba7902e51ba2e9bea0304e32a87993df94` | `83bbc106f01ebc050b0ab0ae47a2fd688d2e25c4d737eba2769042e0913b97ee` | 165 passed, 1 warning in 125.94s (0:02:05) |

- **PR #9 的 review base 是 PR #7 head（`7c1a2dba7902e51ba2e9bea0304e32a87993df94`），不是 main**；對 main 的 diff（SHA-256 `1303f2fa2be7d63e16b29d80a16f68e8638038133fb5367c2946c63246fe8c2f`）只放在 `diff_vs_main.patch` 當背景，verifier 要求 `review_base_is_pr7_head` 且 PR #7 head 是 PR #9 head 的祖先。
- 每個 zip 含：`PACKAGE_MANIFEST.json`（確切 remote head／base、`git diff --binary` 指令與 SHA-256、`git archive` SHA-256、commit 清單、changed files 與 blob id）、完整 diff、changed files 在 head 的內容、`SHA256SUMS.txt`、`tests/`（指令與原始輸出）、`verifier/verify_source_package.py`。
- verifier 重算：commit 存在、base 為 head 的祖先、diff SHA-256、git archive SHA-256、commit 清單、檔案清單與 blob 逐位元、成員清單（MISSING／EXTRA）、README 重新產生、測試輸出摘要；`--online` 另向遠端確認 `refs/pull/N/head`（已執行，通過）。
- 舊的 PR zip（`PR*_review_for_chatgpt.zip`、`PR7_deploy_safety_review.zip` 等）原樣保留，**標為歷史參考**，不被覆寫。
- 這些 package 只涵蓋遠端 PR head；本機未推送的 commit（U7_LOCAL、U9_LOCAL）與整合補丁**不在其中**。

## 7. verifier 加固與回歸（commit `a087ab2`）
七個 verifier（PIT、reconciliation、snapshot、baseline、PR #7／#8／#9 source）對下列情況全部以**非零結束碼＋可讀的 [FAIL]／`VERIFICATION INCOMPLETE` 訊息**失敗，沒有 `KeyError`、沒有未捕捉例外、不以「只驗 CRC」當通過：內容差異（清單同步改寫）、缺清單、extra 檔、缺檔、壞 JSON、未知工具版本、期望 commit 不存在、不是 zip。
回歸腳本 `evidence/2026-11-07_source_packages/verifier_regression.py`，60 個案例、60 個符合要求（`evidence/2026-11-07_source_packages/regression_output/verifier_regression_summary.json`，SHA-256 `f3d8fd1723c3986d…`）。PIT／snapshot／baseline 的整合樹時點檢查改為「package 命名的 commit 存在、內容對應、是目前 HEAD 的祖先」。
