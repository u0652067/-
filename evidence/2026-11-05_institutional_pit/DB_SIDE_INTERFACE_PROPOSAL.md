# 資料庫端窄介面提案（未套用、未授權）

**這是設計與 migration 方案，不是授權。** 沒有任何東西被套用到任何資料庫（含測試以外的所有環境）。

## 為什麼需要
`backend/ops/research_role.sql` 現在對研究登入 `aqt_research` 完全不授與下面五張表的任何權限：

| 表 | 為什麼 |
|---|---|
| `institutional_trades`、`margin_trades`、`valuations` | 固定規則時間（16:30／21:30／17:30）、修訂後只留最後一版，無法證明決策時已知 |
| `raw_payloads` | 含這三個資料集的原始回應 |
| `data_quality_issues` | 旗標可能由上面三張導出，資料表沒有來源與版本欄位 |

前一版提案曾對 `raw_payloads`、`data_quality_issues` 授與 SELECT（因為應用層窄介面 `observed_payloads`／`quality_view` 需要讀它們）。這讓資料庫無法擋下這兩張表。這一版**移除**那兩個授權，研究登入在資料庫層對五張表一律 fail closed。

**代價（要讓審查者清楚）：** 用這個角色連線時，目前的應用層窄介面會失敗（`permission denied`），因為它們透過呼叫者的連線讀這兩張表。受影響的是 `build_universe`、`blocked_securities`、資料版本指紋、`institutional_as_observed`、`raw_payload_marker`——也就是所有回測、評估與因子研究。所以：

- 這個角色**現在不能被套用**；套用只會讓研究功能全部停擺。
- **C3 現在不成立。** `SOURCE_OF_TRUTH.md` 的 C3 只有在「角色」與「資料庫端窄介面」兩者都真正套用、並且應用程式改為呼叫該介面之後才成立。

## 設計：`research_api` 結構描述裡的三個函式
檔案：`backend/alembic/proposed/0005c_research_api.py`（在 `proposed/`，**不在** alembic 版本鏈，`down_revision` 只是參考）。**每個函式都需要決策時間；缺值是錯誤（`RAISE`），不是「全部」。**

| 函式 | 做什麼 | 回傳 |
|---|---|---|
| `research_api.observed_payloads(dataset, since, as_of, decision_at)` | `decision_at` 為空 → 錯誤；只接受 `twse_institutional`（來源 `twse`）與 `tpex_institutional`（來源 `tpex`），其他資料集 → 錯誤；`fetched_at <= decision_at`、`http_status = 200`、`parse_status = 'OK'`、每個資料日取最新版 | `id, data_date, fetched_at, content_gz, sha256` |
| `research_api.raw_payload_marker(since, as_of, decision_at)` | 三個參數都必填：`decision_at` 為空 → 錯誤；`since`／`as_of` 為空或 `since >= as_of` → 錯誤。**與 `observed_payloads` 完全相同的時間與資料範圍契約**：只計入兩個資料集／來源、`data_date > since AND data_date <= as_of`、`fetched_at <= decision_at`、200、解析成功的 payload 的最大 id。窗口外（未來或很早以前）的合法 payload、較晚取得或修訂的 payload 都不會改變它（前一版只有 `decision_at`，窗口外的 payload 仍會改變，已修正） | 一個數字或 `NULL` |
| `research_api.quality_issues(known_at)` | `known_at` 為空 → 錯誤（前一版 `NULL` 會回傳所有歷史與未來旗標，已修正）；只含 `daily_prices`、`corporate_actions`、`trading_restrictions`、`market_indices`；要求 `known_at` 與 `effective_at` 都不晚於它 | 明列欄位（不含 `detail`） |

三個函式 `SECURITY DEFINER`、釘死 `search_path`、`REVOKE ALL … FROM PUBLIC`，只對 `aqt_research` 授與 `EXECUTE`，並對結構描述授與 `USAGE`。函式擁有者需要 `raw_payloads` 與 `data_quality_issues` 的 SELECT；研究登入沒有。白名單與 `aqt.capability` 逐字相同，並有測試比對。

## 以 `aqt_research` 身分的權限驗證（第七輪；在每次都新建、結束即銷毀的拋棄式 PostgreSQL）
`backend/ops/privilege_check.py` 在主機上建立一個全新的 compose 專案（一個 `postgres:16` 容器、沒有公開連接埠、與倉庫的任何資料庫／測試容器無關），**不使用 Alembic**：用最小的結構（五張受限／衍生表加其他表的空殼）和少量合成資料，套用 `ops/research_role.sql` 與本提案的 DDL（原樣；`upgrade()` 對一個只記錄 SQL 的替身執行，記錄下來的語句再執行），然後以 `aqt_research` 實際連線，輸出 `has_table_privilege`／`has_function_privilege`／`has_schema_privilege` 與實際拒絕訊息。完整輸出：`isolation/privilege_check_output.txt`（全部檢查通過）。重點：
- 五張表的 SELECT／INSERT／UPDATE／DELETE／TRUNCATE／REFERENCES／TRIGGER 全部 `f`，實際執行得到 `permission denied for table …`。
- 三個函式：`aqt_research` 有 `EXECUTE`，另一個無權限登入沒有，ACL 裡沒有 PUBLIC；結構描述只有 `USAGE`，沒有 `CREATE`；`aqt_research` 無法建函式、`DROP SCHEMA`、`SET ROLE aqt_owner`、改函式擁有者、在 `public` 建表、替自己授權（授權只是警告，之後仍讀不到）。
- 函式是 `SECURITY DEFINER`，擁有者是拋棄式的 `aqt_owner`（不是超級使用者）。
- 函式回傳值符合時間範圍：窗口外、未來、其他來源或資料集、失敗、未解析的列不會出現；缺 cutoff、缺 since／as_of、反轉或空的範圍、非白名單資料集都得到含 `PIT revision-time risk` 的錯誤。
- 結束後專案的容器、磁碟區、網路都不存在；正式容器逐項不變。
**這只證明提案在拋棄式資料庫裡可行、行為如設計。它不證明 C3 成立**：沒有套用到任何真實資料庫，應用程式沒有呼叫這些函式，研究行程若同時持有應用程式登入，這些全部繞得過。

**資料庫無法分辨 naive 與 aware 的時間**（`timestamptz` 參數永遠是一個時間點），所以拒絕 naive datetime 是應用層（`aqt.capability.require_cutoff`）的責任，這個提案不聲稱資料庫做得到。

**測試的意義（要讓審查者清楚）：** `tests/test_pit_cutoffs.py` 把這些函式本體在**拋棄式測試資料庫**裡建起來（測完 `DROP SCHEMA research_api`），並與 SQLAlchemy 實作逐一比對 10 個 cutoff 的 `observed_payloads`、marker、`quality_issues`，也測缺 cutoff 與非白名單資料集會出錯。這證明**語意一致**；它**不**證明任何角色、權限或 `SECURITY DEFINER` 的邊界被資料庫強制，也沒有在任何其他資料庫套用。資料庫端強制現在**不成立**。

## 套用前要做的事（都未授權、未做）
1. 審查函式本身：它們是新的一道門（`SECURITY DEFINER` 把擁有者的讀取權交給有限的過濾）。
2. 應用程式端：`ResearchSession.observed_payloads`、`raw_payload_marker`、`quality_view` 改為呼叫這些函式（`func.research_api.…`），並讓測試以研究登入執行。目前**沒有**這個程式碼。
3. 在拋棄式資料庫上同時建立擁有者角色、`aqt_research`、函式，用研究登入跑完整回測與因子研究，並證明直接讀五張表被資料庫拒絕、函式只回傳白名單內容。
4. 研究命令必須在不含應用程式登入（`AQT_DATABASE_URL`）的環境執行，否則角色形同虛設（`PIT_INTEGRATION_PLAN.md` 步驟 7）。
5. 正式庫：停服務、做驗證過的備份、由有管理權限的人執行；回退是 `DROP SCHEMA research_api CASCADE` 與取消角色。

## 沒解決的
- 同程序惡意程式碼仍然無法隔離（與角色無關）。
- 即使全部做完，`raw_payloads` 的函式回傳的是兩個法人資料集的原始回應，這是設計上要提供的內容；它保證的是「決策時間之後取得的版本不會出現」，不是「看不到法人資料」。
- 品質旗標仍是整類排除，不是逐筆判斷（要來源欄位的 migration，另案）。
