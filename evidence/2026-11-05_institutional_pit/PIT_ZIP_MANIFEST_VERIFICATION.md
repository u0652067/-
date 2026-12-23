# PIT review zip：純讀取式 manifest 驗證

> **2026-11-07 更新：本檔最末新增第三輪 zip 的檢查（見「第三輪 zip」一節）。** 以下 2026-11-06 的內容針對前一版 zip（程式 commit `678b280`，SHA-256 `6b9af1f8…bd6cb`），已被取代。** 獨立審查之後 PIT 程式變了（見 `INDEPENDENT_REVIEW_REQUEST.md`），新 zip 還沒有用同樣的獨立腳本逐項驗證；新 zip 的內部一致性只由建置時的斷言檢查。下面的 `E:/aqt-integ` 一節仍然有效（工作樹沒有動），但它含的是舊 PIT 程式。


- zip：`data/reports/PIT_institutional_review.zip`
- zip SHA-256：`6b9af1f8d5330cdcee6d2d28af5ffe5167cf0f7be750fc12cdd7b6dbe7bfd6cb`
- 驗證的 commit：`678b2809b93db7cb5d7485a4ccbd5a0e294b1bc6`
- 結果：**全部相符**（71／71 項）

驗證只讀 zip 與 git 物件，沒有修改任何測試、程式、zip 或證據檔；沒有連網，沒有執行 Docker。

| 類別 | 檢查 | 結果 | 細節 |
|---|---|---|---|
| zip | zip opens and every member passes the CRC test | 相符 | 136 members |
| manifest | SHA256SUMS lists exactly the members (no extra, none missing) | 相符 | listed 135, members 135 |
| manifest | every listed SHA-256 matches the member content | 相符 | 135/135 match; bad: [] |
| commit | the package states this commit in README and REVIEW_SUMMARY | 相符 | 678b2809b93db7cb5d7485a4ccbd5a0e294b1bc6 |
| commit | the commit is on claude/pit-institutional | 相符 |  |
| commit | base is main cbd07ba | 相符 |  |
| commit | diff in the package equals git diff origin/main...commit | 相符 |  |
| commit | every changed file in the package equals the blob at the commit | 相符 | 93 files; mismatches: [] |
| evidence | 03_RISK_ACCEPTANCE_NOTE.md = evidence/2026-11-05_institutional_pit/RISK_ACCEPTANCE_NOTE.md at the commit | 相符 | ccab74ddb986 |
| evidence | 04_TEST_SET_DIFF.md = evidence/2026-11-05_institutional_pit/TEST_SET_DIFF.md at the commit | 相符 | 3378e841c48a |
| evidence | 05_FUTURE_SOLUTION_DESIGN.md = evidence/2026-11-05_institutional_pit/FUTURE_SOLUTION_DESIGN.md at the commit | 相符 | 3ca53a1e0bd3 |
| evidence | 06_DESIGN_AND_LIMITS.md = evidence/2026-11-05_institutional_pit/DESIGN_AND_LIMITS.md at the commit | 相符 | 2991da46b437 |
| evidence | 07_institutional_20261102_evidence.json = evidence/2026-11-05_institutional_pit/institutional_20261102_evidence.json at the commit | 相符 | 88aaaca0aaca |
| evidence | 08_institutional_20261102_field_changes.csv = evidence/2026-11-05_institutional_pit/institutional_20261102_field_changes.csv at the commit | 相符 | 90b82c5a6663 |
| evidence | 09_read_only_evidence_script.py = evidence/2026-11-05_institutional_pit/inst_evidence.py at the commit | 相符 | 619e08d5036d |
| evidence | 10_pit_test_output_full.txt = evidence/2026-11-05_institutional_pit/pit_test_output_full.txt at the commit | 相符 | 3811a3b3f4f8 |
| evidence | 13_ENTRY_COVERAGE_MATRIX.md = evidence/2026-11-05_institutional_pit/ENTRY_COVERAGE_MATRIX.md at the commit | 相符 | c03231879247 |
| evidence | 15_runtime_refusal_log.txt = evidence/2026-11-05_institutional_pit/runtime_refusal_log.txt at the commit | 相符 | c5b6e3bce9d6 |
| evidence | 16_runtime_refusal_script.py = evidence/2026-11-05_institutional_pit/runtime_refusal_script.py at the commit | 相符 | 4b7ec4586ba1 |
| evidence | 20_INTEGRATION_FAILURES.md = evidence/2026-11-05_institutional_pit/INTEGRATION_FAILURES.md at the commit | 相符 | 9d115a857bba |
| evidence | 21_six_failures_full_tracebacks.txt = evidence/2026-11-05_institutional_pit/integration_pit_plus_pr9_test_output_full.txt at the commit | 相符 | e323dd601dd6 |
| evidence | 22_integration_fixes.patch = evidence/2026-11-05_institutional_pit/integration_fixes.patch at the commit | 相符 | cc84fffb4190 |
| evidence | 23_integration_all_passed_full.txt = evidence/2026-11-05_institutional_pit/integration_all_passed_full.txt at the commit | 相符 | afa6e8355563 |
| evidence | 25_research_refusal_tests.txt = evidence/2026-11-05_institutional_pit/integration_research_refusal_tests.txt at the commit | 相符 | 79441ce92ad8 |
| evidence | 26_audit_allow_tests.txt = evidence/2026-11-05_institutional_pit/integration_audit_allow_tests.txt at the commit | 相符 | f74b73c46e67 |
| evidence | 29_lock_tamper_build_refused.txt = evidence/2026-11-05_institutional_pit/lock_tamper_build_refused.txt at the commit | 相符 | 0676013fb67c |
| evidence | 30_lock_rebuild_identical.txt = evidence/2026-11-05_institutional_pit/lock_rebuild_identical.txt at the commit | 相符 | 86f57b64b896 |
| evidence | ROOT_CAUSE_AND_REPRODUCIBILITY.md = evidence/2026-11-05_institutional_pit/ROOT_CAUSE_AND_REPRODUCIBILITY.md at the commit | 相符 | 47cba430be7b |
| evidence | THREAT_MODEL_AND_BOUNDARY.md = evidence/2026-11-05_institutional_pit/THREAT_MODEL_AND_BOUNDARY.md at the commit | 相符 | 4ab0b5901cd3 |
| evidence | 14_proposed_migration_0005b.py = alembic/proposed blob | 相符 |  |
| code | 27_code/requirements.lock = backend/requirements.lock at the commit | 相符 | 00b637bcf4eeca3c |
| code | 27_code/Dockerfile = backend/Dockerfile at the commit | 相符 | 41c2ff5e2c806e51 |
| code | 27_code/ops/research_role.sql = backend/ops/research_role.sql at the commit | 相符 | 6d841b0c6b70f6c3 |
| code | 27_code/aqt/capability.py = backend/aqt/capability.py at the commit | 相符 | 0cd5415e609cf0ff |
| evidence | 24_seed_runs_v3/env.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/integ/full_seed_0.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/integ/full_seed_1.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/integ/full_seed_15.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/integ/full_seed_39.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/integ/full_seed_unset.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/integration_fixes.patch = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/pit/full_seed_0.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/pit/full_seed_1.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/pit/full_seed_15.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/pit/full_seed_39.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/pit/full_seed_unset.txt = repository blob | 相符 |  |
| evidence | 24_seed_runs_v3/seed_matrix_raw.txt = repository blob | 相符 |  |
| tests | PIT output is complete (summary count = PASSED lines, 0 failed, 0 skipped) | 相符 | 325 passed, 1 warning in 209.02s (0:03:29); PASSED lines 325 |
| tests | integration output is complete (summary count = PASSED lines, 0 failed, 0 skipped) | 相符 | 401 passed, 1 warning in 347.53s (0:05:47); PASSED lines 401 |
| tests | pit seed unset: complete, 325 passed, 1 warning in 209.02s (0:03:29) | 相符 | PASSED lines 325 |
| tests | pit seed 0: complete, 325 passed, 1 warning in 204.55s (0:03:24) | 相符 | PASSED lines 325 |
| tests | pit seed 1: complete, 325 passed, 1 warning in 204.99s (0:03:24) | 相符 | PASSED lines 325 |
| tests | pit seed 15: complete, 325 passed, 1 warning in 203.94s (0:03:23) | 相符 | PASSED lines 325 |
| tests | pit seed 39: complete, 325 passed, 1 warning in 204.75s (0:03:24) | 相符 | PASSED lines 325 |
| tests | pit: the five seed runs list the same tests | 相符 | 325 tests |
| tests | integ seed unset: complete, 401 passed, 1 warning in 347.53s (0:05:47) | 相符 | PASSED lines 401 |
| tests | integ seed 0: complete, 401 passed, 1 warning in 346.87s (0:05:46) | 相符 | PASSED lines 401 |
| tests | integ seed 1: complete, 401 passed, 1 warning in 345.05s (0:05:45) | 相符 | PASSED lines 401 |
| tests | integ seed 15: complete, 401 passed, 1 warning in 346.54s (0:05:46) | 相符 | PASSED lines 401 |
| tests | integ seed 39: complete, 401 passed, 1 warning in 345.77s (0:05:45) | 相符 | PASSED lines 401 |
| tests | integ: the five seed runs list the same tests | 相符 | 401 tests |
| tests | seed_matrix_raw records an exit code 0 for all ten runs | 相符 |  |
| tests | the full outputs (10_, 23_) equal the "unset" runs | 相符 |  |
| lock | requirements.lock sha256 equals the value recorded in env.txt, ROOT_CAUSE and 30_lock_rebuild | 相符 | 00b637bcf4eeca3c |
| lock | every pinned package has at least one sha256 and the pins equal the pip freeze that was recorded | 相符 | 41 pins, 41 hashes |
| lock | exact versions in env.txt (pip freeze) equal the versions in the lockfile | 相符 |  |
| digest | base image digest in Dockerfile = digest in env.txt, ROOT_CAUSE and 30_lock_rebuild | 相符 | sha256:e695ab189fa2d082b |
| digest | Dockerfile installs with --require-hashes | 相符 |  |
| digest | Python version recorded | 相符 |  |
| status | STATUS_FOR_CHATGPT.md records this zip SHA-256 and this commit | 相符 | 6b9af1f8d5330cdc |
| files | zip on disk = zip hashed above (the file the report is about) | 相符 |  |

## 這個驗證證明的與不證明的
- 證明：zip 內每個檔案的 SHA-256 與清單一致；每個證據、程式、鎖定檔都等於 git 在該 commit 的內容；測試輸出完整（摘要數 = PASSED 行數、0 失敗、0 skip）；十組 seed 輸出的測試名單相同；鎖定檔的版本等於當時記錄的 `pip freeze`，基底映像 digest 在 Dockerfile 與所有文件中一致。
- **不證明**：映像 ID（記錄值，重建後會變，無法離線重驗）；鎖定檔的雜湊是否仍等於套件庫現在發佈的 wheel（需要連網下載，這次沒有做）；基底映像的 digest 現在是否仍可從登錄庫取得；測試輸出是否真的由那個 commit 執行出來（只能證明輸出自洽且與記錄的命令、commit 一致）。
- 包內的 `STATUS` 不在 zip 裡，zip 對應 commit `678b280`；之後的 commit 只增加文件，不在包內。

## 暫時整合工作樹 `E:/aqt-integ`（保留，不得清理）
記錄時間：2026-11-06。以下為唯讀查詢結果，沒有修改工作樹。

| 項目 | 值 |
|---|---|
| 路徑／分支 | `E:/aqt-integ`／`tmp/integ-all`（只在本機） |
| HEAD | `d602d11dcbb431eeb28861d82169e741a7830140`（tmp integration step 2；父 `8eb3203`） |
| 基準 | 從 PIT 程式 commit `34e6721`（`678b280` 的祖先，之後只加證據文件）起，依序併入：step 1＝PR #9 `85f9457`（PR #7 `972d9e7` 為其祖先）；step 2＝PR #8 `5c894ae` |
| 工作樹狀態 | **未提交修改 10 個檔案**（143 增／10 減，`git diff HEAD` 共 309 行，git blob hash `8caba5c1623df91c6c70b40c108b970f00370f79`）：`0006_factor_studies.py`、`cli.py`、`reconcile.py`、`dataview.py`、`engine.py`、`factors.py`、`table_audit.py`、`test_observed_pit.py`、`test_reconciliation.py`、`test_research.py` |
| 這些修改的副本 | 整合修正補丁 `integration_fixes.patch`（SHA-256 `CC84FFFB4190B80CBD4D313CDBDAE577254A6C1F6A11F4188CCBF469526789E4`） |
| 結果 | 401 passed，5 組 PYTHONHASHSEED 一致 |

保留理由：這是暫時整合的證據。未提交的修正只存在於這個工作樹與補丁；刪除工作樹會失去重跑 401 項測試的現場。保留到獨立審查完成並由使用者明確授權清理為止。

重跑方式（不改動工作樹以外的東西）：在 `E:/aqt-integ\backend` 以和 PIT 相同的命令跑測試（見 `INDEPENDENT_REVIEW_REQUEST.md`），預期 401 passed。若工作樹遺失，可由 `tmp/integ-all` 的兩個提交加上 `integration_fixes.patch` 重建，但需先確認補丁 SHA-256。

**更正：** 先前回覆曾提示可用 `git worktree remove --force E:/aqt-integ` 移除工作樹。該建議撤回；未執行，工作樹完整保留。

## 第三輪 zip（2026-11-07，建於 `cc9dc15`）
由一支唯讀腳本在建置後檢查，**不是**前一輪那支獨立的 71 項腳本；因此是內部一致性檢查，不是獨立驗證。
| 檢查 | 結果 |
|---|---|
| zip CRC（`testzip`） | 通過 |
| zip SHA-256 | `240f851ef861998325d0b37791b7a32fe97bbef1c4bdaa7f508faf5706cc8c66` |
| `SHA256SUMS.txt` 與所有成員 | 204 個成員（含 SHA256SUMS 自己）一致，沒有多或少 |
| `02_changed_files/`、`27_code/`、`24_seed_runs_v5/`、`23_integration_pit2/`、證據文件與測試輸出 對 git 分支上的 blob | 192 項逐位元相同，0 不符 |
| `01_diff_…diff` 對 `git diff origin/main...claude/pit-institutional` | 相同 |
| 測試輸出 | PIT 五組都是 360 passed；整合五組都是 436 passed；各組名單一致；無 FAILED／ERROR |
| `requirements.lock` SHA-256 | `00b637bcf4eeca3c10d70712f6a867f04373797a663be2fc8e40839b1df0fb7b`（與前一版相同） |
| 舊工作樹 `E:/aqt-integ` | HEAD `d602d11dcbb431eeb28861d82169e741a7830140`，10 個未提交修改，與之前相同 |
不證明的：容器映像本身（本輪沒有重建映像）、套件索引上的雜湊是否仍有效、測試輸出是否真實（只證明彼此一致）。
