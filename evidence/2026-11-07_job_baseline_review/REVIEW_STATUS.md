# REVIEW_STATUS：不可變外部 baseline 審查包

**狀態：snapshot 之前的竄改已由「不可變外部 baseline」關閉（對有 baseline 的 job 2065）；沒有 baseline 的新工作一律拒絕；資料庫端防護仍只是提案（未套用）；job 2065 在你重新驗收並核准之前不得視為正式已驗收；正式庫沒有任何改變。**

| 項目 | 值 |
|---|---|
| 整合工作樹 | `E:/aqt-integ-pit2`，分支 `tmp/integ-pit2`，commit `7889bbd`（修補 7；程式與文件同一個 commit，之後沒有變更） |
| job 2065 baseline | manifest SHA-256 `9db3dbb91496ba80d2d819eedc5b4c905cd07545305332cd1b4c9b9d8770c03d`（釘在程式內） |
| 全部測試 | 每個種子 **608 passed、0 skipped**（五個獨立專案）；定向取證 127 passed |
| 未關閉的風險 | `job_runs` 無資料庫保護（提案未套用）；baseline 只涵蓋有早期外部證據的工作；job 2065 **不得**視為正式已驗收 |
| 正式庫 | `0003`；沒有 `job_reconciliations`；沒有寫入；容器前後相同 |
| 下一步 | **等待獨立審查；任何推送、合併、migration、正式庫寫入、重啟、部署或清理均需使用者另行核准** |
