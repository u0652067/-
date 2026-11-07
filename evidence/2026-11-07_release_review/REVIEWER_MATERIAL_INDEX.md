# 審查者最小材料索引（2026-11-07）

| 要審的 | 路徑 | SHA-256／commit | 測試結果 | 已知限制 | 需要的明確核准 |
|---|---|---|---|---|---|
| 總覽與 gate | `evidence/2026-11-07_release_review/RELEASE_REVIEW_MANIFEST.md` | JSON：`d6394a140f2cd7ebc179ead9c10c9da1f40ab131ccae97f18efd004196c22ca5` | 見 manifest | 不證明任何 PR 可合併 | G1–G11 逐項 |
| PR #7 | `refs/pull/7/head` | `7c1a2dba7902e51ba2e9bea0304e32a87993df94`；diff `ca18cdeb8a0d81c7…` | 153 passed（單 seed，本輪） | 本機多 1 個未推送 commit | G1 |
| PR #9 | `refs/pull/9/head` | `c5045f65047916e384f2151ba9df27f3ea67f233`；diff `1303f2fa2be7d63e…` | 165 passed（單 seed，本輪） | 無一次性／snapshot／baseline；本機多 5 個未推送 commit | G2 |
| PR #8 | `refs/pull/8/head` | `5c894ae386aea8cd6c9e5cfb64c49541dea1e928`；diff `fe7e231b133c32ba…` | 154 passed（單 seed，本輪） | `0006` 鏈與 PR #9 衝突 | G3 |
| PIT | 分支 `claude/pit-institutional`（本機） | 程式 `96f0c066c60bb4619558301307798610de54cfef`；分支 `a087ab244687b0b145ced83b3e425dfc72664e23` | 438 passed ×5（先前） | C3 未成立；同程序不受信任策略不受保護 | G4 |
| 整合補丁 | `tmp/integ-pit2`（`E:/aqt-integ-pit2`） | `7889bbd2f52bef36ee13c82f2bfc4b2665d6e78e`；僅補丁 `ff04d8e1ecdb3193…` | 608 passed ×5，0 skipped | 不是任何 PR commit | G5 |
| job 2065 | `JOB_2065_APPROVAL_CHECKLIST.md` | baseline `9db3dbb91496ba80d2d819eedc5b4c905cd07545305332cd1b4c9b9d8770c03d` | 拋棄式庫測試 | 未對正式庫執行 | G9 |
| migration／提案 | `MIGRATION_DECISION_TABLE.md` | — | 拋棄式庫／回滾交易 | 全部未授權 | G6–G8、G10、G11 |
| 重驗 | `revalidate/revalidate.py`、`revalidate_output/revalidate_summary.json` | 見下 | 見下 | verifier 內嵌的時點檢查（見下） | — |

## Artifact 分類：哪些現在可作核准依據、哪些只是歷史參考
| artifact | 分類 | 理由 | SHA-256 |
|---|---|---|---|
| `data/reports/PIT_institutional_review.zip` | 可作核准依據，**僅限它自己聲明的整合／PIT／reconciliation 內容**（整合補丁不是任何 PR） | PIT application layer; verifier hardened (integration time-point fixed) and passing; C3 not established | `87d152182a0b4357…` |
| `data/reports/PR5_review_for_chatgpt.zip` | 僅為歷史參考，**不可作為核准依據** | no member list, no verifier: only whole-file SHA-256/CRC can be checked | `fed785ad7ae41ed1…` |
| `data/reports/PR6_review_for_chatgpt.zip` | 僅為歷史參考，**不可作為核准依據** | no member list, no verifier | `b3ec9ba730f4dfb5…` |
| `data/reports/PR7_deploy_safety_review.zip` | 僅為歷史參考，**不可作為核准依據** | older per-PR package: has SHA256SUMS but no independent verifier; superseded by PR7_source_review.zip for approval | `777fa904f217380a…` |
| `data/reports/PR7_review_for_chatgpt.zip` | 僅為歷史參考，**不可作為核准依據** | no member list, no verifier | `6676716a3518a55d…` |
| `data/reports/PR7_source_review.zip` | **可作核准依據**（新 source package） | PR #7 source package: exact head/base, recomputable diff SHA-256, SHA256SUMS, raw test output, own independent verifier (hardened); regression-tested | `fd9bc3f09858ea03…` |
| `data/reports/PR8_phase2_research_review.zip` | 僅為歷史參考，**不可作為核准依據** | older per-PR package: has SHA256SUMS but no independent verifier; superseded by PR8_source_review.zip | `fa2dd5f1a4eef576…` |
| `data/reports/PR8_review_for_chatgpt.zip` | 僅為歷史參考，**不可作為核准依據** | no member list, no verifier | `8f8e6794ed9cd76d…` |
| `data/reports/PR8_source_review.zip` | **可作核准依據**（新 source package） | PR #8 source package (same) | `e42ba01080508305…` |
| `data/reports/PR9_job_reconciliation_review.zip` | 僅為歷史參考，**不可作為核准依據** | older per-PR package: has SHA256SUMS but no independent verifier; superseded by PR9_source_review.zip | `8748c4b8ae4c41c3…` |
| `data/reports/PR9_source_review.zip` | **可作核准依據**（新 source package） | PR #9 source package; review base is the PR #7 head, diff against main only as context | `6ec27508628d6300…` |
| `data/reports/RECONCILIATION_BASELINE_review.zip` | 可作核准依據，**僅限它自己聲明的整合／PIT／reconciliation 內容**（整合補丁不是任何 PR） | job 2065 baseline, pre-snapshot tamper tests, DB-side proposals; verifier hardened and passing; integration tree is NOT a PR | `44ced44ae5df53a5…` |
| `data/reports/RECONCILIATION_SNAPSHOT_review.zip` | 可作核准依據，**僅限它自己聲明的整合／PIT／reconciliation 內容**（整合補丁不是任何 PR） | snapshot tamper detection; verifier hardened and passing | `41f6497565b3ecc5…` |
| `data/reports/RECONCILIATION_review.zip` | 可作核准依據，**僅限它自己聲明的整合／PIT／reconciliation 內容**（整合補丁不是任何 PR） | append-only / truth table / once-per-job; verifier hardened and passing | `21a99990fb1975b0…` |

## 全新臨時目錄的唯讀重驗結果（`C:\Users\ak870\AppData\Local\Temp\relreview_fresh_ibiak80u`，Python 3.12.10，isolated=True）
所有 zip 先**複製**到全新空目錄再計算；沒有刪除任何東西，沒有改任何程式、資料庫或既有檔案。

| zip | SHA-256（重算） | 成員 | 與 manifest 相符且 CRC 正常 | zip 內 SHA256SUMS 逐成員重算 |
|---|---|---:|:--:|:--:|
| `data/reports/PIT_institutional_review.zip` | `87d152182a0b435771ec6d99d169f6139d0698e3c6dfe09fc249f3262ee77844` | 391 | ✔ | ✔ |
| `data/reports/PR5_review_for_chatgpt.zip` | `fed785ad7ae41ed1b3ad583df8fabce032ed2cc12f5a40c7042c19c1f455da64` | 3 | ✔ | —（無） |
| `data/reports/PR6_review_for_chatgpt.zip` | `b3ec9ba730f4dfb5002533b6308fc734f9c48ba0e5265666595c692643f72d31` | 4 | ✔ | —（無） |
| `data/reports/PR7_deploy_safety_review.zip` | `777fa904f217380a7fd2049ee2ded4f5bc4930f80bceda58d207a9975d93d302` | 47 | ✔ | ✔ |
| `data/reports/PR7_review_for_chatgpt.zip` | `6676716a3518a55d8d38d618fe47e2ac2db3f18f9c5766fec67ef778ecb18079` | 9 | ✔ | —（無） |
| `data/reports/PR7_source_review.zip` | `fd9bc3f09858ea0321b77901c76404b317a34f3518847ad828ff130369be52bf` | 52 | ✔ | ✔ |
| `data/reports/PR8_phase2_research_review.zip` | `fa2dd5f1a4eef5769947ca97f4e6b8b2f483029c6966c1bc31cf7b2fa53f5b62` | 32 | ✔ | ✔ |
| `data/reports/PR8_review_for_chatgpt.zip` | `8f8e6794ed9cd76d8a2e53258455f3a5845462fc17c4dfa5ba19f376213cc526` | 5 | ✔ | —（無） |
| `data/reports/PR8_source_review.zip` | `e42ba01080508305b976b4825c4fbf036c86b7169d903845327d9aa56bd5adf0` | 37 | ✔ | ✔ |
| `data/reports/PR9_job_reconciliation_review.zip` | `8748c4b8ae4c41c310ac593169a36f1d850e0425b9d1605619ef58ad5c5a6bd8` | 39 | ✔ | ✔ |
| `data/reports/PR9_source_review.zip` | `6ec27508628d6300c89bbae9a3d2df34e0efb8b9a89425dd2b951a0b3b8792e8` | 27 | ✔ | ✔ |
| `data/reports/RECONCILIATION_BASELINE_review.zip` | `44ced44ae5df53a53f955aa17f89f61c790645cdbdce76b17865495237df62a6` | 102 | ✔ | ✔ |
| `data/reports/RECONCILIATION_SNAPSHOT_review.zip` | `41f6497565b3ecc527a0a390e7f6e8968d3071a40333ca8aca21efe7ee8aeb33` | 77 | ✔ | ✔ |
| `data/reports/RECONCILIATION_review.zip` | `21a99990fb1975b044b5964941ef1d2a0952e22c8c0b4f4d6a4a6239e7d41c8d` | 61 | ✔ | ✔ |

**baseline 重算**：從 baseline zip 內的 manifest 重算 canonical SHA-256 = `9db3dbb91496ba80d2d819eedc5b4c905cd07545305332cd1b4c9b9d8770c03d`；與程式副本內的釘住值、與 release manifest 相同：**True**；檔案本身（含換行）SHA-256 與 manifest 記載相同：True；四個來源檔雜湊重算皆相符：True。

**verifier 在副本上執行**（原始副本應通過；刻意差異應被偵測，且**不依賴 zip 內的 manifest**）：

| verifier | 版本 | 結束碼 | 摘要 | 判定 |
|---|---|---:|---|---|
| PIT | original copy | 0 | SUMMARY: ALL CHECKS PASSED | 符合預期 |
| PIT | deliberate difference: member_changed_sums_rewritten (02_changed_files/CHANGELOG.md) | 1 | SUMMARY: 1 CHECK(S) FAILED | 符合預期 |
| RECONCILIATION | original copy | 0 | SUMMARY: ALL CHECKS PASSED | 符合預期 |
| RECONCILIATION | deliberate difference: member_changed_sums_rewritten (READINESS_TRUTH_TABLE.md) | 1 | SUMMARY: 1 CHECK(S) FAILED | 符合預期 |
| SNAPSHOT | original copy | 0 | SUMMARY: ALL CHECKS PASSED | 符合預期 |
| SNAPSHOT | deliberate difference: member_changed_sums_rewritten (REVIEW_STATUS.md) | 1 | SUMMARY: 1 CHECK(S) FAILED | 符合預期 |
| SNAPSHOT | deliberate difference: sums_removed (SHA256SUMS.txt removed) | 1 | SUMMARY: VERIFICATION INCOMPLETE - cannot continue: the package has no SHA256SUMS.txt member list: it cannot be verified (a CRC check alone is not verification) | 符合預期 |
| BASELINE | original copy | 0 | SUMMARY: ALL CHECKS PASSED | 符合預期 |
| BASELINE | deliberate difference: member_changed_sums_rewritten (BASELINE_REVIEW.md) | 1 | SUMMARY: 1 CHECK(S) FAILED | 符合預期 |
| BASELINE | deliberate difference: sums_removed (SHA256SUMS.txt removed) | 1 | SUMMARY: VERIFICATION INCOMPLETE - cannot continue: the package has no SHA256SUMS.txt member list: it cannot be verified (a CRC check alone is not verification) | 符合預期 |

「member_changed_sums_rewritten」＝改動一個成員一個空白，並把 zip 內的 SHA256SUMS.txt **改寫成與被改內容一致**；zip 自己的清單因此全部相符，只有對 git blob 的逐位元比對與重新產生的檢查能抓到——四個 verifier 都抓到。「sums_removed」＝直接拿掉 SHA256SUMS.txt：verifier 以 `KeyError` 失敗（結束碼 1，有偵測到，但不是漂亮的錯誤訊息；沒有修改 verifier）。

## 重驗發現的不一致（如實列出；前一輪的兩個時點假陽性已修正）
1. **舊假陽性 A（PIT verifier，2 項失敗）**：`integration HEAD is 24b54d0…`、`step 8 merge has parents …`。原因：檢查把整合樹的目前 HEAD 與建包當時的 commit 比對相等，而整合樹之後已前進。
   **修正**：verifier 現在驗證「package 命名的整合 commit 存在於整合儲存庫、與 package 內容對應（merge 父親檢查改在該 commit 上做）、且是目前 HEAD 或其祖先」；commit 不存在或內容不符仍然失敗（反例：`bad_commit` 案例）。
2. **舊假陽性 B（snapshot verifier，1 項失敗）**：`the integration worktree is clean and at the integration commit`。同一原因，同樣修正（工作樹乾淨 ＋ package 的 commit 是目前 HEAD 的祖先）。baseline verifier 有相同的檢查，一併修正。
3. **舊缺陷 C（snapshot／baseline／其他 verifier）**：缺 `SHA256SUMS.txt` 時以未處理的 `KeyError` 結束；壞 JSON、未知工具版本、期望 commit 不存在、缺檔時也是未處理例外或沒有可讀訊息。**修正**：全部改為可讀的 `[FAIL]` 行與 `SUMMARY: VERIFICATION INCOMPLETE - …`，結束碼 1（未預期的內部錯誤結束碼 2，同樣明說「不是通過」）。
4. **回歸測試找到的新缺口 D**：PR source package 的 `README.md` 被改一個空白並同步改寫 SHA256SUMS 時，第一版 verifier 沒有抓到（`regression_output/try1_SOURCE.json` 保留了這個失敗的紀錄）。已修：README 由重新計算的 manifest 值重新產生並逐位元比對。
5. 仍然存在的限制：5 個舊 `PR*_review_for_chatgpt.zip` 沒有成員清單也沒有 verifier，只能驗整包 SHA-256／CRC；3 個較新的舊 PR zip 有清單但沒有獨立 verifier。它們被標為歷史參考，不能作為核准依據。PIT verifier 沒有 JSON 檔可損壞、snapshot verifier 的工具版本取自 git 而非 zip，所以這兩個組合沒有 `bad_json`／`unknown_tool` 反例（見回歸摘要，已如實略過）。
