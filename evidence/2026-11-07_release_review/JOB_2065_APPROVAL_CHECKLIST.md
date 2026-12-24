# job 2065 — 人工核准前置清單（正式庫 `reconcile-job --record` 之前）

**沒有由核准者確認下面第 1 節的每一個指紋之前，不得在正式庫執行 `reconcile-job --record`。** 這份清單不是核准；所有核取方塊現在都是空的。
目前狀態：正式庫仍是 `0003`，沒有 `job_reconciliations`，`job_runs` 第 2065 列是 RUNNING；從未對正式庫執行 baseline 比對。

## 1. 要由核准者確認的指紋（請用自己的環境獨立重算，不要信任本檔）
| ☐ | 項目 | 值 | 如何獨立重算 |
|---|---|---|---|
| ☐ | baseline manifest canonical SHA-256（**釘住值**） | `9db3dbb91496ba80d2d819eedc5b4c905cd07545305332cd1b4c9b9d8770c03d` | 讀 `evidence/2026-11-05_job_2065_reconciliation/job_2065_baseline_manifest.json`，`json.dumps(obj, sort_keys=True, separators=(",",":"), ensure_ascii=True)` 的 UTF-8 取 SHA-256 |
| ☐ | 同一檔案的原始位元組 SHA-256（含結尾換行；**不是**釘住值） | `4ddb6ac51d64dcd5c4c87939d3f1bd0601d53e618d1567f80c487d72561c7030` | `Get-FileHash` |
| ☐ | 釘住值在程式內的位置 | `aqt/data/job_baseline.py::PINNED_BASELINES[2065]`（整合 commit `7889bbd2f52bef36ee13c82f2bfc4b2665d6e78e`） | 讀該檔 |
| ☐ | baseline review zip SHA-256 | `44ced44ae5df53a53f955aa17f89f61c790645cdbdce76b17865495237df62a6`（706,368 bytes，102 成員） | `Get-FileHash data\reports\RECONCILIATION_BASELINE_review.zip` |
| ☐ | snapshot review zip SHA-256 | `41f6497565b3ecc527a0a390e7f6e8968d3071a40333ca8aca21efe7ee8aeb33` | 同上 |
| ☐ | reconciliation review zip SHA-256 | `21a99990fb1975b044b5964941ef1d2a0952e22c8c0b4f4d6a4a6239e7d41c8d` | 同上 |
| ☐ | 本 release manifest JSON SHA-256 | `d6394a140f2cd7ebc179ead9c10c9da1f40ab131ccae97f18efd004196c22ca5` | 同上 |
| ☐ | baseline 的四個來源檔 SHA-256 | 見 manifest 的 `sources`（唯讀 JSON、逐列 CSV、原始檔鏡像清單、事件記錄） | 對 `evidence/2026-11-05_job_2065_reconciliation/` 重算 |
| ☐ | 要用的程式與映像 | 由核准後建立的不可變映像（尚未建立）；映像內必須有 `job_baseline.py` 與上列釘住值，且 baseline 檔需另外掛載（映像不含 evidence 目錄） | 屆時填入映像 ID，並確認映像內 `PINNED_BASELINES` |

## 2. 前置條件（每一項本身都需要另外核准；現在都**未授權**）
1. 合併／採用含 `0005a` 的程式（PR #9 ＋ 整合補丁，gate G2／G5）。
2. 依 `MIGRATION_PLAN_0004_0005.md` 套用 `0004`、`0005`、`0005a`（gate G6／G7）：停服務窗口避開 07:40／17:45／19:30／22:15、備份並還原驗證、前後全表稽核。
3. 建立核准的不可變映像並確認其內容。
4. 核准者寫下 `--reason` 與 `--by` 的文字。

## 3. 正式庫的唯讀比對項目（`record` 內部先做；任何不符就拒絕）
`reconcile-job --record` 會**先讀 baseline、再以唯讀交易查現況**，逐欄逐雜湊比較（對 job 2065 共 133 個欄位＝job 8＋資料集 8×14＋總計 3＋payload id 清單 1＋各表列數 9；實際數目寫入證據的 `baseline.fields_compared`）：
- `job_runs` 第 2065 列：id、job_name、status=RUNNING、started_at（UTC 微秒）、end_state=UNFINISHED（無 finished_at）、資料日、params、result、error（無）。
- 八個資料集各自：raw_payload_id、payload sha256、抓取時間、http_status、parse_status、gz 大小、回應筆數、資料庫筆數、來自該回應的列數、值差異=0、ok。
- 總計：rows_compared=8,838、rows_matching=8,838、rows_sha256（逐列清單雜湊）。
- 寫入範圍：payload id 清單（15730–15738）與各表列數（行情 2,407、法人 2,227、融資券 2,224、估值 1,980、指數 267、公司事件 1，其餘 0）。
- 另外建議核准者**手動**再做（不是 `record` 的一部分）：磁碟上 `data/raw` 八個檔案的 SHA-256 與 manifest 的 payload sha256 相同。

## 4. 預期的拒絕條件（任一成立 → 不寫入、結束碼非 0、日期維持不可用）
沒有 `--baseline`／沒有釘住值；baseline 檔不存在；baseline 不是合法 JSON、schema 或工具版本未知、缺資料集／欄位、含空值、時間不是 UTC 微秒格式；baseline 雜湊與釘住值不同；baseline 屬於別的 job；job 2065 已有 reconciliation（一個工作只記一次）；job 不是 `daily_update`／不是 RUNNING／開始不到 2 小時；現行列或資料集範圍與 baseline **任何**欄位或雜湊不同；八個資料集有任何缺少 payload；`reason`／`executed_by` 空白。
測試證據：11 種 snapshot 前竄改、baseline 失效情況、無 baseline 的新工作（`evidence/2026-11-07_job_baseline_review/PRE_SNAPSHOT_TAMPER_RESULTS.md`）。**這些是拋棄式資料庫的合成資料測試，不是對正式庫的證明。**

## 5. 會新增的唯一 reconciliation 記錄（`job_reconciliations`，正好 +1 列）
| 欄位 | 內容 |
|---|---|
| `id` / `reconciled_at` | 資料庫產生（序號、伺服器時間） |
| `job_run_id` | 2065 |
| `outcome` | `DATA_COMPLETE`（預期；若查核結果為 `DATA_INCOMPLETE`，核准者應停止並重新決策——沒有取代程序） |
| `reason` | 核准者撰寫（不得空白） |
| `method` | `reconcile.METHOD` 全文（唯讀交易、八資料集逐列比對…） |
| `method_version` | `2026-11-07.3` |
| `verified_at` | 執行當下 |
| `evidence`（JSONB） | 鍵：job_run_snapshot, job_run_snapshot_sha256, baseline, rows_compared, rows_matching, rows_sha256, method, method_version, written_scope, job_run_id, job_status_in_job_runs, job_result_in_job_runs, data_date, started_at, verified_at, same_day_jobs, datasets, downstream, checks, outcome；其中 `baseline` 內嵌完整 manifest、`manifest_sha256`=`9db3dbb91496ba80d2d819eedc5b4c905cd07545305332cd1b4c9b9d8770c03d`、`comparison`=`IDENTICAL`、`pinned_in_code`=true |
| `evidence_sha256` | 上列證據（sort_keys JSON）的 SHA-256 |
| `executed_by` | 核准者撰寫 |

執行前後必須做**正式庫全表稽核**（列數＋內容雜湊，`aqt.table_audit`）：預期只有 `job_reconciliations` 0→1；`job_runs` 第 2065 列維持 RUNNING 且位元組不變；`system_state` 的 readiness 旗標只在之後的 `integrity-check` 才會改變。
成功後 `integrity-check` 才會把 11-02 放行；若之後 `job_runs` 第 2065 列被改動，snapshot 檢查會 fail closed。

## 6. 指令範本（僅供核准者閱讀；**現在不得執行**）
```
docker compose run --rm --no-deps -v <baseline 目錄>:/baseline:ro api python -m aqt.cli reconcile-job --job-id 2065 --record --baseline /baseline/job_2065_baseline_manifest.json --reason "<核准者撰寫>" --by "<核准者>"
```
`--baseline-sha256` 對 job 2065 已內建釘住；若提供不同值會被拒絕。

## 7. 已知限制（核准時要知道）
baseline 的 `job_name`、`params`、`end_state` 是由證據導出（`derivations`），不是原始擷取欄位；`job_runs` 無資料庫保護；snapshot／baseline 只做偵測；沒有對正式庫跑過 baseline 比對；`DATA_INCOMPLETE` 沒有取代程序；`record` 的比對與 INSERT 不在同一個交易（之後的 snapshot 檢查是第二道）。
