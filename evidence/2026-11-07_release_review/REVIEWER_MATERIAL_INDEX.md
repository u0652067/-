# 審查者最小材料索引（2026-11-07）

| 要審的 | 路徑 | SHA-256／commit | 測試結果 | 已知限制 | 需要的明確核准 |
|---|---|---|---|---|---|
| 總覽與 gate | `evidence/2026-11-07_release_review/RELEASE_REVIEW_MANIFEST.md` | JSON：`210a1a1e779b67abae96a41f19664cb3a91f3798324822b6eb78afa75dcbf135` | 見 manifest | 不證明任何 PR 可合併 | G1–G11 逐項 |
| PR #7 | `refs/pull/7/head` | `7c1a2dba7902e51ba2e9bea0304e32a87993df94`；diff `ca18cdeb8a0d81c7…` | 153 passed（單 seed，本輪） | 本機多 1 個未推送 commit | G1 |
| PR #9 | `refs/pull/9/head` | `c5045f65047916e384f2151ba9df27f3ea67f233`；diff `1303f2fa2be7d63e…` | 165 passed（單 seed，本輪） | 無一次性／snapshot／baseline；本機多 5 個未推送 commit | G2 |
| PR #8 | `refs/pull/8/head` | `5c894ae386aea8cd6c9e5cfb64c49541dea1e928`；diff `fe7e231b133c32ba…` | 154 passed（單 seed，本輪） | `0006` 鏈與 PR #9 衝突 | G3 |
| PIT | 分支 `claude/pit-institutional`（本機） | 程式 `96f0c066c60bb4619558301307798610de54cfef`；分支 `fe49c446293c9ee96371029ed94b4224d743dbcb` | 438 passed ×5（先前） | C3 未成立；同程序不受信任策略不受保護 | G4 |
| 整合補丁 | `tmp/integ-pit2`（`E:/aqt-integ-pit2`） | `7889bbd2f52bef36ee13c82f2bfc4b2665d6e78e`；僅補丁 `ff04d8e1ecdb3193…` | 608 passed ×5，0 skipped | 不是任何 PR commit | G5 |
| job 2065 | `JOB_2065_APPROVAL_CHECKLIST.md` | baseline `9db3dbb91496ba80d2d819eedc5b4c905cd07545305332cd1b4c9b9d8770c03d` | 拋棄式庫測試 | 未對正式庫執行 | G9 |
| migration／提案 | `MIGRATION_DECISION_TABLE.md` | — | 拋棄式庫／回滾交易 | 全部未授權 | G6–G8、G10、G11 |
| 重驗 | `revalidate/revalidate.py`、`revalidate_output/revalidate_summary.json` | 見下 | 見下 | verifier 內嵌的時點檢查（見下） | — |

## 全新臨時目錄的唯讀重驗結果（`C:\Users\ak870\AppData\Local\Temp\relreview_fresh_zyn4g61_`，Python 3.12.10，isolated=True）
所有 zip 先**複製**到全新空目錄再計算；沒有刪除任何東西，沒有改任何程式、資料庫或既有檔案。

| zip | SHA-256（重算） | 成員 | 與 manifest 相符且 CRC 正常 | zip 內 SHA256SUMS 逐成員重算 |
|---|---|---:|:--:|:--:|
| `data/reports/PIT_institutional_review.zip` | `87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844` | 391 | ✔ | ✔ |
| `data/reports/PR5_review_for_chatgpt.zip` | `fed785ad7ae41ed1b3ad583df8fabce032ed2cc12f5a40c7042c19c1f455da64` | 3 | ✔ | —（無） |
| `data/reports/PR6_review_for_chatgpt.zip` | `b3ec9ba730f4dfb5002533b6308fc734f9c48ba0e5265666595c692643f72d31` | 4 | ✔ | —（無） |
| `data/reports/PR7_deploy_safety_review.zip` | `777fa904f217380a7fd2049ee2ded4f5bc4930f80bceda58d207a9975d93d302` | 47 | ✔ | ✔ |
| `data/reports/PR7_review_for_chatgpt.zip` | `6676716a3518a55d8d38d618fe47e2ac2db3f18f9c5766fec67ef778ecb18079` | 9 | ✔ | —（無） |
| `data/reports/PR8_phase2_research_review.zip` | `fa2dd5f1a4eef5769947ca97f4e6b8b2f483029c6966c1bc31cf7b2fa53f5b62` | 32 | ✔ | ✔ |
| `data/reports/PR8_review_for_chatgpt.zip` | `8f8e6794ed9cd76d8a2e53258455f3a5845462fc17c4dfa5ba19f376213cc526` | 5 | ✔ | —（無） |
| `data/reports/PR9_job_reconciliation_review.zip` | `8748c4b8ae4c41c310ac593169a36f1d850e0425b9d1605619ef58ad5c5a6bd8` | 39 | ✔ | ✔ |
| `data/reports/RECONCILIATION_BASELINE_review.zip` | `44ced44ae5df53a53f955aa17f89f61c790645cdbdce76b17865495237df62a6` | 102 | ✔ | ✔ |
| `data/reports/RECONCILIATION_SNAPSHOT_review.zip` | `41f6497565b3ecc527a0a390e7f6e8968d3071a40333ca8aca21efe7ee8aeb33` | 77 | ✔ | ✔ |
| `data/reports/RECONCILIATION_review.zip` | `21a99990fb1975b044b5964941ef1d2a0952e22c8c0b4f4d6a4a6239e7d41c8d` | 61 | ✔ | ✔ |

**baseline 重算**：從 baseline zip 內的 manifest 重算 canonical SHA-256 = `9db3dbb91496ba80d2d819eedc5b4c905cd07545305332cd1b4c9b9d8770c03d`；與程式副本內的釘住值、與 release manifest 相同：**True**；檔案本身（含換行）SHA-256 與 manifest 記載相同：True；四個來源檔雜湊重算皆相符：True。

**verifier 在副本上執行**（原始副本應通過；刻意差異應被偵測，且**不依賴 zip 內的 manifest**）：

| verifier | 版本 | 結束碼 | 摘要 | 判定 |
|---|---|---:|---|---|
| PIT | original copy | 1 | SUMMARY: 2 CHECK(S) FAILED | **不符預期** |
| PIT | deliberate difference: member_changed_sums_rewritten (02_changed_files/CHANGELOG.md) | 1 | SUMMARY: 3 CHECK(S) FAILED | 符合預期 |
| RECONCILIATION | original copy | 0 | SUMMARY: ALL CHECKS PASSED | 符合預期 |
| RECONCILIATION | deliberate difference: member_changed_sums_rewritten (READINESS_TRUTH_TABLE.md) | 1 | SUMMARY: 1 CHECK(S) FAILED | 符合預期 |
| SNAPSHOT | original copy | 1 | SUMMARY: 1 CHECK(S) FAILED | **不符預期** |
| SNAPSHOT | deliberate difference: member_changed_sums_rewritten (REVIEW_STATUS.md) | 1 | SUMMARY: 2 CHECK(S) FAILED | 符合預期 |
| SNAPSHOT | deliberate difference: sums_removed (SHA256SUMS.txt removed) | 1 | (no SUMMARY; KeyError: 'SHA256SUMS.txt') | 符合預期 |
| BASELINE | original copy | 0 | SUMMARY: ALL CHECKS PASSED | 符合預期 |
| BASELINE | deliberate difference: member_changed_sums_rewritten (BASELINE_REVIEW.md) | 1 | SUMMARY: 1 CHECK(S) FAILED | 符合預期 |
| BASELINE | deliberate difference: sums_removed (SHA256SUMS.txt removed) | 1 | (no SUMMARY; KeyError: 'SHA256SUMS.txt') | 符合預期 |

「member_changed_sums_rewritten」＝改動一個成員一個空白，並把 zip 內的 SHA256SUMS.txt **改寫成與被改內容一致**；zip 自己的清單因此全部相符，只有對 git blob 的逐位元比對與重新產生的檢查能抓到——四個 verifier 都抓到。「sums_removed」＝直接拿掉 SHA256SUMS.txt：verifier 以 `KeyError` 失敗（結束碼 1，有偵測到，但不是漂亮的錯誤訊息；沒有修改 verifier）。

## 重驗發現的不一致（如實列出）
1. **PIT verifier 的原始副本有 2 項失敗**（`integration HEAD is 24b54d0…`、`step 8 merge has parents …`）；**snapshot verifier 有 1 項失敗**（`the integration worktree is clean and at the integration commit`）。原因相同：這些檢查在審查包建立當下固定了「整合工作樹的 HEAD」，而整合樹在之後的修補 6、7 已前進（現在 `7889bbd`）。這是時點檢查的預期結果，不是資料或雜湊不一致；其餘檢查（雜湊、blob 相同、測試輸出、隔離、正式容器）全部通過。我沒有為了讓它通過而改 verifier 或整合樹。要完整重現當時的結果，需要把整合樹放回當時的 commit（涉及工作樹操作，未做）。
2. 11 個 zip 中有 5 個舊 `PR*_review_for_chatgpt.zip` 沒有 SHA256SUMS，也沒有獨立 verifier：只能驗證雜湊與 CRC；它們是早期 PR 的審查包，內容不在這次 gate 的範圍。
3. 沒有其他不一致：11 個 zip 的 SHA-256 與 CRC 與 manifest 相同。
