# snapshot 之前的竄改（拋棄式資料庫，合成資料；每個檔案是測試當下產生的）

流程：先取得可信 baseline（代表 2026-11-05 的唯讀擷取），**然後**改動 job 或其資料集範圍，**再**嘗試 `record`。每一種都被拒絕，沒有任何 reconciliation 列、沒有任何資料表（含 `job_runs` 本身，在竄改之後）被這次嘗試改動。最後一欄顯示：如果沒有 baseline、只看現況，這個被改過的狀態會被當成新基準（或至少產出 snapshot）——這正是 baseline 要關閉的缺口。

| 竄改（baseline 之後、record 之前） | 類別 | record 結果 | 訊息（節錄） | reconciliation 列 | 其他表被改動 | 若只看「現況」的唯讀查核 |
|---|---|---|---|---|---|---|
| `status='FAILED', finished_at=now()` | 狀態 | 拒絕 | job 5 is daily_update/FAILED: only a stuck daily_update… | 0 | 無 | 查核本身就拒絕（job 5 is daily_update/FAILED: only a stu…） |
| `started_at` +1 微秒 | 開始時間 | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.started_… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_COMPLETE` |
| `params.date` 改成前一個交易日 | 資料日 | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.data_dat… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |
| `params` 加入 `{"scope":"TWSE_ONLY"}` | params／範圍 | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.params… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_COMPLETE` |
| `result` 寫入內容 | result | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.result… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_COMPLETE` |
| `job_name='sync_securities'` | 名稱 | 拒絕 | job 5 is sync_securities/RUNNING: only a stuck daily_update… | 0 | 無 | 查核本身就拒絕（job 5 is sync_securities/RUNNING: only a…） |
| `error` 寫入文字 | 錯誤文字 | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: job.error_sh… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_COMPLETE` |
| 某檔 `close` +1 | 資料集範圍（值） | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: datasets.tws… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |
| 刪除該日全部融資券列 | 資料集範圍（列數） | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: datasets.tpe… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |
| 刪除該日全部本益比列 | 資料集範圍（列數） | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: datasets.tpe… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |
| 刪除一檔行情列 | 資料集範圍（列數） | 拒絕 | job 5 or its data scope is not what the immutable baseline says; nothing was written. Differs in: datasets.tws… | 0 | 無 | 照樣產出 snapshot，結論 `DATA_INCOMPLETE` |

另有：baseline 檔缺失、雜湊錯誤、沒有釘住值、schema／工具版本未知、缺資料集、重複資料集、缺欄位、空值、非 UTC 時間（`+08:00`、無時區）、JSON key 順序／縮排（不影響雜湊）的測試，見 `tests/test_job_baseline.py`。
