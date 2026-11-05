# 法人資料未來資料洩漏：查核、防護與遷移設計

狀態：**風險未關閉。** 本機分支 `claude/pit-institutional`，基於 main `cbd07ba`，沒有推送、沒有合併、沒有套用 migration，正式資料庫未寫入。

## 1. 2026-11-02 查核結果（唯讀）
完整資料：`institutional_20261102_evidence.json`、`institutional_20261102_field_changes.csv`（每個改變的欄位一列）。

| 市場 | 版本 | raw_payload_id | 擷取時間（台北） | sha256 前 12 碼 | 筆數 |
|---|---|---:|---|---|---:|
| 上市 | 第一版 | 15718 | 17:45:10 | `b508c3b5f188` | 1,340 |
| 上市 | 第二版 | 15733 | 22:15:10 | `e106ef295d33` | 1,343 |
| 上櫃 | 第一版 | 15721 | 17:45:21 | `e84f11e13a25` | 884 |
| 上櫃 | 第二版 | 15736 | 22:15:22 | `0c5f25ed0395` | 884 |

- **差異：** 41 檔、145 個欄位值：上市 33 檔改變、3 檔新增，上櫃 5 檔改變。
- **同一交易日修訂：** 兩版回應裡的日期都是 2026-11-02。回應內容雜湊都重新驗證相符。
- **舊版被覆寫：** 是。`upsert_institutional` 用 `ON CONFLICT DO UPDATE`，`institutional_trades` 只留第二版，資料列指向 15733、15736。第一版只留在只能新增的 `raw_payloads`。
- **`available_at` 沒反映修訂：** 全部仍是 16:30，比第二版的實際取得時間早約 5 小時 45 分。

## 2. 其他日期與資料集（全庫調查）
| 資料集 | 天數 | 抓過兩次 | 兩次內容不同 |
|---|---:|---:|---:|
| 上市法人 | 1,902 | 3 | 3 |
| 上櫃法人 | 1,902 | 3 | 2 |
| 上市融資券 | 1,902 | 3 | 2 |
| 上櫃融資券 | 1,902 | 3 | 2 |
| 上市行情 | 2,047 | 3 | 0 |
| 上櫃行情 | 2,047 | 3 | 0 |
| 上市估值 | 1,902 | 3 | 0 |
| 上櫃估值 | 1,902 | 3 | 0 |

- 有比對機會的只有 3 天（11-02、11-03、11-04）。法人**幾乎每次都不同**，所以這不是偶發。
- 融資券的差異是 17:45 還沒公布，回應是空的，不是修訂；但實際公布時間一樣沒有被觀測。
- **行情與估值 3 天沒有差異，只證明這 3 天，不能推論歷史都沒有修訂。**
- 2019 到 2026-10 的資料是回補時一次抓的，只有最終版，沒有當時的版本，修訂時間**無法取得**。

## 3. 目前是否已經洩漏
**到目前的回測都沒有用到。** 查過 main 與 PR #8 分支：`aqt/research`、`aqt/indicators`、`universe.py`、`tradability.py`、`fundamentals.py` 都不讀這三張表。

讀取這些表的只有：
| 位置 | 用途 | 處理 |
|---|---|---|
| `api/main.py` | 顯示資料 | 不是研究，保留 |
| `quality.py` | 當日資料品質檢查 | 不是研究，保留 |
| `integrity.py` | 筆數與覆蓋 | 不是研究，保留 |
| `pipeline.py`、`repository.py` | 寫入 | 保留 |

## 4. 暫時封鎖規則（已實作，不需要 migration）
1. `institutional_trades`、`margin_trades`、`valuations` **不得用於任何回測、因子研究或選股**。`observed.RESTRICTED_TABLES` 列出，靜態測試 `test_restricted_tables_are_not_read_by_any_research_or_selection_code` 掃描程式碼，違反就測試失敗。
2. 法人資料唯一可用路徑是 `DataView.institutional_observed()`：只用 `raw_payloads.fetched_at <= 決策時間` 的回應，不用 `available_at`。
3. 沒有觀測就沒有資料，不回退到 `institutional_trades`。
4. **歷史 fail closed：** 2026-11-01 以前的交易日都是事後才抓到，對當時的決策時間一律回傳空資料，等於不可用於歷史研究。
5. 融資券、估值目前沒有可用路徑，**不允許用於任何研究**。

規則的極限：靜態測試擋的是這個程式庫內的寫法。有人直接寫 SQL 查詢，或把名稱藏起來，測試抓不到。資料庫層沒有權限限制，因為那需要改 schema 或帳號。

## 5. 需要的 schema 方案
**不做 migration 也能成立的部分：** 封鎖規則與 as-observed 讀取都已生效，因為第一版仍在 `raw_payloads`，而它只能新增。

**不做 migration 消除不了的部分：**
- `institutional_trades` 仍是覆寫式，`available_at` 仍是 16:30。這張表本身維持有風險，只能靠「不讀它」。
- 讀取要即時解析原始回應，範圍大時很慢。

**提案：** `backend/alembic/proposed/0005b_institutional_observations.py`，新增只能新增的 `institutional_observations`，每個版本一列，含 `observed_at` 與 `raw_payload_id`。檔案不在 `alembic/versions/`，所以任何指令都不會套用它。

| 影響 | 內容 |
|---|---|
| 既有歷史資料 | 不改動。可由 `raw_payloads` 回填，`observed_at` 用 `fetched_at`，所以舊日期對舊決策仍是空的。修訂時間**不會被補出來** |
| 資料量 | 約 1,902 天 × 2 市場，約 450 萬列；回填要另外演練 |
| 資料品質 | 不影響現有檢查。新增的檢查可以統計修訂比例 |
| backtest readiness | `technical_backtest_ready` 不受影響，因為它不依賴這些資料。不建議新增 `institutional_backtest_ready=true`；歷史不可用 |
| migration 順序 | `down_revision` 目前寫 `0005`，要等 PR #7、#8、#9 的處理決定後改接當時的 head，並重新演練 |
| 正式影響 | 尚未套用，也未授權 |

資料列寫入端也要在 migration 後改為同時寫 `institutional_observations`。這次沒有改寫入流程，因為凍結中不動排程程式。

## 6. 限制
- `fetched_at` 是**這個系統收到**的時間，不是來源公開時間。兩者之間的修訂看不到，而且 22:15 之後的修訂也要等下次抓取才知道。這是保守方向，不會造成洩漏，只會比實際晚。
- 目前每天最多抓兩次，所以只看得到這兩個時點的版本。
- 未來資料才有可用的觀測版本，要累積才可能用於研究，而且可用年數短。
- 同一交易日 17:45 前沒有版本，所以 18:00 決策看到的是 17:45 版。
- 這個修正不證明其他 available_at 規則正確。財報與月營收是別的規則，不在這次範圍。

## 7. 回退方案
- **程式：** 本分支沒有合併。要撤回只要不合併；合併後可 revert，不影響資料，也沒有 schema 變更。
- **資料：** 本分支不寫任何資料。
- **提案 migration：** 尚未套用。若之後套用，表是獨立新增的，尚無紀錄時可 downgrade；寫入後依部署計畫的政策，從備份還原。
- **封鎖規則：** 撤銷封鎖不代表風險消失。要先有證據與審查，不建議撤銷。

## 8. 與凍結分支的關係
- 沒有修改 PR #7、#8、#9。
- PR #9 的 `test_reconciliation_never_lets_data_in_before_it_was_known` 檢查 `DataView` 沒有 `institutional`、`margin`、`valuations` 屬性；本分支的方法名是 `institutional_observed`，不會衝突。
- PR #7 也改了 `CHANGELOG.md`、`TASKS.md`，整合時可能要處理衝突。
