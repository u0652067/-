# 「防護」一詞的唯一定義（Source of Truth）

這份文件決定誰可以說「production 有 PIT 防護」，以及可以說到哪裡。其他文件、PR 說明、對話裡的說法，與這份衝突時，以這份為準。

## 一、production 防護成立的三個條件
「production 的研究受到 PIT 防護」**只有**在下列三項**同時**成立時才可以說：

| | 條件 | 怎麼確認 |
|---|---|---|
| **C1** | 研究只走受控的 `ResearchSession` 路徑（含 raw_payloads、data_quality_issues 的窄介面；研究命令入口 `factor-study`、`research-registry`、`reconcile-job` 的直接入口測試；狀態：「PIT 防護未完成：資料庫端強制與資料庫角色未成立，同程序不受信任策略不受保護；研究 CLI 在未設定研究登入時僅有應用層（C3 未成立）」） | 程式在 main 上（PIT 已合併）；`tests/test_research_boundary.py` 與 `tests/test_observed_pit.py` 在 CI／本機通過 |
| **C2** | 正在執行的是特定的容器映像：由合併後的 main commit 建出的 `aqt-backend:main-<commit>`，基底映像以 digest 釘住，`requirements.lock` 含雜湊並以 `--require-hashes` 安裝 | `/api/health` 的 `build_commit` 與 `schema.match`；`docker image inspect` 的 revision 標籤；`pip freeze` 與鎖定檔相同 |
| **C3** | 研究命令使用資料庫角色 `aqt_research`（沒有三張受限表的權限），而且**研究在沒有應用程式登入的環境裡執行** | 角色已建立；研究服務的環境變數只有 `AQT_RESEARCH_DATABASE_URL`；沙箱與正式環境各做過「用該登入讀三張表被資料庫拒絕」的驗證 |

> **C3 的範圍（第二次更正，2026-11-07）**：提案的 `aqt_research` 角色現在對五張表——`institutional_trades`、`margin_trades`、`valuations`、`raw_payloads`、`data_quality_issues`——**完全沒有任何權限**（`backend/ops/research_role.sql`，靜態測試固定）。前一版曾對後兩張授與 SELECT，已移除。代價：應用層窄介面（`observed_payloads`、`quality_view`）透過呼叫者的連線讀這兩張表，用研究登入就會 `permission denied`，所以回測、評估、因子研究在這個角色下**全部無法執行**，直到資料庫端窄介面（`research_api` 函式，`DB_SIDE_INTERFACE_PROPOSAL.md`、`backend/alembic/proposed/0005c_research_api.py`）存在、審查、套用，而且應用程式改為呼叫它。
> **C3 僅在「角色」與「資料庫端窄介面」兩者都真正套用後才成立。現在兩者都沒有套用，C3 不成立，資料庫端強制也不成立。**
> 第七輪補充：在每次都新建、結束即銷毀的拋棄式 PostgreSQL 裡，以 `aqt_research` 身分連線，記錄了五張表的 `has_table_privilege` 全為 `f`、實際的 `permission denied`、三個函式只有 `EXECUTE`、回傳值符合時間與資料日期範圍（`isolation/privilege_check_output.txt`）。**這只證明提案可行，不證明 C3 成立**：沒有套用到任何真實資料庫，應用程式沒有呼叫這些函式。研究指令在未設定研究登入時只有應用層（預設）或直接拒絕（`AQT_RESEARCH_REQUIRE_LOGIN=true`），輸出一律標示「C3 未成立」。
> 第六輪補充：提案函式（`research_api.*`）的時間截止語意（缺 cutoff 就出錯、marker 只計入 `decision_at` 之前取得的白名單 payload、品質旗標同時要求 `known_at` 與 `effective_at` 不晚於 cutoff）已在拋棄式測試資料庫中與應用層實作逐項比對，**但這只證明語意一致，不證明任何角色或權限被資料庫強制**。應用層的 `require_cutoff` 才是現在唯一的強制點，而且同程序不受信任的策略可以繞過它。

### 目前各條件的實際狀態（2026-11-06）
| 條件 | 狀態 |
|---|---|
| C1 | **只在本機分支**（`claude/pit-institutional`）與暫時整合。沒有推送，沒有合併 |
| C2 | **不成立。** 正在執行的容器是 2026-11-03 建的舊映像（`68aa0369…`）；含防護的 main 映像還不存在 |
| C3 | **不成立。** 角色（已改為對五張表 fail closed）與資料庫端窄介面（`research_api`）都只有提案，沒有套用；套用角色而沒有窄介面會讓所有研究命令停擺；研究命令的環境裡有應用程式登入 |

**所以現在 production 沒有這個防護，任何文件都不可以寫成「production 已受 PIT 防護」。**

### 哪種組合可以說什麼
| C1 | C2 | C3 | 可以說 | 不可以說 |
|---|---|---|---|---|
| ✔ | ✘ | ✘ | 「本機分支上，正常研究路徑已有防護」（**現況**） | 任何關於 production 的防護 |
| ✔ | ✔ | ✘ | 「部署的映像中，正常程式碼不會誤用三張受限表」 | 「研究資料被隔離」；任何對抗同程序惡意程式或直接資料庫帳號的說法 |
| ✔ | ✔ | ✔ | 「研究登入無法讀取三張受限表，不論應用程式碼怎麼寫」 | 「應用程式登入、資料庫管理者、備份檔也受保護」；「同程序惡意程式無法取得資料」（只有在研究確實在另一個沒有應用程式憑證的環境裡執行時，這句才有意義） |

## 二、三種威脅模型的保護範圍
### 威脅 1：正常程式碼誤用（寫研究、策略、因子、選股的人不小心用到不該用的資料）
| 保護 | 不保護 |
|---|---|
| 研究入口拿到的是 `ResearchSession`：沒有連線、`bind`、`commit`、`query`、`exec_driver_sql`；原生 SQL、DDL 拒絕 | 研究入口**外**的程式碼寫的原生 SQL（不分類） |
| 受限資料集（法人、融資券、估值）與不在允許清單的資料表一律拒絕；寫入只准研究自己的紀錄表；必須宣告用途 | **允許清單內的資料表，是否依 `available_at` 過濾，由 `DataView` 負責，`ResearchSession` 不檢查。** 例如研究程式直接查 `financial_statements` 而沒有加 `available_at <= 決策時間`，守門不會攔（`raw_payloads`、`data_quality_issues` 已不在清單內，不屬於這一類） |
| 研究邏輯的匯入圖碰不到資料庫、設定、ingest、稽核模組、API；語法測試禁止驅動程式、環境變數、動態匯入、`eval` | 沒有被測試覆蓋的新模組（新模組要靠測試與審查，不會自動被約束；匯入圖與語法測試會掃描 `aqt.research.*`） |
| 稽核服務只回摘要、研究內拒絕、結果標記且不可被研究入口接收 | `AuditRecord` 被取出成普通 dict 之後的傳遞（研究邏輯本身匯入不到稽核模組，這是補償） |
| `raw_payloads` 與 `data_quality_issues` 只經窄介面（見第三節） | 研究外的程式、稽核服務、API 對這兩張表的讀寫（本來就是它們的工作） |
| 掃描器若出現，必須通過測試才算接上守門 | — |

### 威脅 2：同一個 Python 程序裡有意繞過的惡意程式碼
| 保護 | 不保護 |
|---|---|
| **沒有保證。** 唯一做的是減速：語法測試與匯入圖會抓常見手法（`importlib`、`__import__`、`eval`、`exec`、`gc`、`ctypes`、`environ`、`psycopg`、`create_engine`） | 讀 `ResearchSession._session`（有測試記錄這件事）、`gc` 取物件、`ctypes`、改別的模組、`sys.modules`、直接用程序環境裡的 `AQT_DATABASE_URL` 連線、在研究入口外做任何事 |

Python 在同一個程序內做不到隔離。要有保證，只能把研究放到**另一個程序、另一個環境、另一個資料庫登入**（C3 的完整形式）。在那之前，不得宣稱對這種威脅有保護。

### 威脅 3：直接用資料庫帳號
| 保護 | 不保護 |
|---|---|
| **只有 C3 成立時**：以 `aqt_research` 登入的連線，資料庫本身拒絕讀三張受限表，也不能改研究以外的資料 | 應用程式登入（ingest、API、稽核服務都用它）、`postgres` 超級使用者、`psql`、`pg_dump`、備份檔、`/data/raw` 的原始回應副本、任何知道密碼的人 |
| — | C3 不成立時：**完全不保護**。目前就是這個狀態 |

## 三、特別資料表（本輪更正）
前一版曾寫「`raw_payloads` 與 `data_quality_issues` 在研究允許清單內」。**那個設計有缺陷，已更正，待再審**：
- `raw_payloads` **不在**研究允許清單。研究只能經 `ResearchSession.observed_payloads`（兩個法人資料集、來源比對、`fetched_at <= decision_at` 在方法內套用）與 `raw_payload_marker`（一個數字）。直接 select 一律被 `ResearchSession` 拒絕。這個限制由 `ResearchSession` 與測試強制，**不是**資料庫權限（C3 才是）。
- 兩張表在 `RESEARCH_FORBIDDEN_TABLES`，該集合在允許清單之前檢查：把名稱加回 `RESEARCH_READ_TABLES` 不會重新開洞（有測試）。
- `data_quality_issues` **不在**研究允許清單。研究只能經 `quality_view(known_at)`：`dataset` 白名單（`daily_prices`、`corporate_actions`、`trading_restrictions`、`market_indices`）加上 `known_at`／`effective_at` 截止。由受限資料導出的旗標與未宣告的來源一律不可見。限制：資料表沒有來源欄位，所以是整類排除。
- 同程序：`ResearchSession._session` 可被同一程序的程式碼存取。**硬限制：不受信任的策略程式碼不可在持有 Session 的同一程序執行。** 只有本倉庫內經審查的策略是被支持的情況。
- API 的 `?purpose=display` 仍會回傳原始法人值（帶 `X-PIT-Not-For-Research`）。

## 四、使用規則
1. 任何文件、PR、回報提到「防護」時，必須說明是 C1、C2、C3 的哪幾項成立。
2. 「待獨立審查」只代表測試與證據可被審查，**不代表防護在 production 成立**。
3. 條件的狀態改變（合併、映像換新、角色建立）時，更新本檔「目前各條件的實際狀態」，並附驗證證據。
4. 沒有 C3 時，不得把「研究路徑已防護」說成「資料已隔離」。
