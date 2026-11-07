# REVIEW_STATUS：release-review gate

**狀態：已整理成可逐項核准的 gate（G1–G11）；全部「未決定」。維持凍結：不得推送、合併、套用 migration／提案 SQL、寫正式資料庫、重建或重啟服務、部署、開始 PHASE 3 以後功能或清理工作樹。**

| 項目 | 值 |
|---|---|
| release manifest | `RELEASE_REVIEW_MANIFEST.md`／`.json`（JSON SHA-256 `210a1a1e779b67abae96a41f19664cb3a91f3798324822b6eb78afa75dcbf135`） |
| PR #7／#8／#9 遠端 head | `7c1a2db`／`5c894ae`／`c5045f6`；本輪各自隔離實跑 153／154／165 passed |
| 未推送的 commit | 本機 `claude/deploy-safety` +1、`claude/job-reconciliation` +5、PIT 分支、整合樹（`7889bbd`，608×5） |
| job 2065 | `JOB_2065_APPROVAL_CHECKLIST.md`；baseline `9db3dbb91496ba80…`；**未確認指紋前不得執行正式 `--record`** |
| migration／部署 | `MIGRATION_DECISION_TABLE.md`：全部未授權、現在不可套用 |
| 重驗 | 全新目錄；11 個 zip 雜湊／CRC 全部相符；刻意差異被偵測；PIT／snapshot verifier 的時點檢查因整合樹前進而失敗（已說明） |
| 下一步 | **等待人類對每個 gate 的決定** |
