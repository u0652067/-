# 風險驗收說明

**結論：風險未關閉。** 封鎖已生效，但只在未合併的本機分支。這份說明不是接受風險，而是列出審查所需的事實。

## 三張表為何都受影響
| 資料表 | `available_at` | 影響原因 | 證據強度 |
|---|---|---|---|
| `institutional_trades` | 固定 16:30 | **已實測修訂**：同一交易日內容改變，舊值被覆寫 | 強：3 天比對，上市 3 天、上櫃 2 天不同 |
| `margin_trades` | 固定 21:30 | 實際公布時間沒有觀測。17:45 回應是空的，22:15 才有資料；同樣是覆寫式。沒有觀測到「有資料後又修訂」，但比對機會太少，無法排除 | 中：時間未驗證，修訂未證實 |
| `valuations` | 固定 17:30 | 實際公布時間沒有觀測，同樣是覆寫式。3 天兩次回應相同，只代表這 3 天 | 弱：未發現差異，但無法證明沒有 |

三張表的共同問題：時間是規則推定，不是觀測；寫入是 `ON CONFLICT DO UPDATE`，後來的值蓋掉先前的值，`available_at` 不變。所以全部封鎖，而不是只封鎖已實測修訂的那張。

## 41 檔／145 個欄位值的範圍與限制
**涵蓋：** 2026-11-02，法人資料，上市與上櫃，17:45 與 22:15 兩個回應。

| 市場 | 改變 | 新增 | 檔數 |
|---|---:|---:|---:|
| 上市 | 33 | 3 | 36 |
| 上櫃 | 5 | 0 | 5 |
| 合計 | 38 | 3 | 41 |

逐項在 `institutional_20261102_field_changes.csv`，由 `inst_evidence.py` 唯讀產生。

**限制：**
- 只有一天的逐欄比對。11-03、11-04 也不同，但沒有逐欄展開。
- 只看到兩個時點。17:45 前、兩次之間、22:15 之後的版本都看不到。
- 這是「第二版相對第一版」的差異。第二版不一定是最終版。
- 不知道來源實際修訂的時間，也不知道修訂原因。
- 全部歷史 1,902 天中，只有 3 天抓過兩次，沒有辦法估計歷史修訂比例。
- 數量很小不代表影響很小：改變的欄位包含買賣超，單一欄位可以差很多（例如上市一檔的投信賣出由 649,000 變成 20,649,000）。

## raw_payloads 保留舊版、業務表覆寫舊版的證據
| 項目 | 結果 | 證據 |
|---|---|---|
| 第一版還在 `raw_payloads` | 15718（上市）、15721（上櫃），sha256 重新計算相符 | `institutional_20261102_evidence.json` 的 `versions` |
| 第二版也在 | 15733、15736，sha256 相符 | 同上 |
| 業務表只指向第二版 | 1,343 列指向 15733，884 列指向 15736 | 同檔 `stored_rows_point_to` |
| 業務表現值都等於第二版 | 145 個欄位全部相符 | `all_stored_equal_second_version=true`；CSV 的 `stored_equals_second` |
| 業務表沒有第一版的值 | 沒有版本欄位，只有一列 | schema；`_upsert` 的 `ON CONFLICT DO UPDATE` |
| `available_at` 沒變 | 全部 2026-11-02 16:30 | `stored_rows_point_to` |
| `raw_payloads` 不可改 | 只能新增觸發器 | migration 0002 |

## 封鎖證明
- 回測、Walk-forward、樣本外、選股、`DataView` 全部讀取方法都在 `research_guard` 內。
- 這個守門在資料庫連線層檢查每個查詢，所以繞過 `DataView` 直接寫 SQL 也會被拒絕，不只是掃描程式碼。
- 錯誤訊息都含 `PIT revision-time risk`。
- 對帳：`TEST_SET_DIFF.md`、`pit_test_output_full.txt`。

## 限制
- 守門要求入口有被標記。新的入口忘記標記時，執行時不會擋；`test_every_public_dataview_read_is_guarded` 只涵蓋 `DataView`。
- 守門靠比對 SQL 字串中的資料表名，透過 view、函式或動態字串可能繞過。
- 因子研究在 PR #8，本分支沒有 `factors.py`。整合時要加上 `factors_guard.patch`，見 `TEST_SET_DIFF.md`。
- 沒有掃描器程式。第一個使用 `ScanRun`、`StockScore` 的程式會讓 `test_no_scanner_exists_yet_outside_the_guard` 失敗，強制檢查。
