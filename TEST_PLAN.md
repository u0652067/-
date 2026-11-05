# TEST_PLAN

## 原則
- 每個階段都必須有可重跑的自動化測試；「沒有測試」= 未完成。
- 單元測試用純函式與已知答案（參考值或獨立實作對照）。
- 資料庫相關測試跑在真的 PostgreSQL（`aqt_test`，每個測試重建 schema 並執行全部 migration），因為稽核規則寫在觸發器裡。
- 外部來源以 `httpx.MockTransport` 離線模擬；合成資料全部標註 `SYNTHETIC`，只存在 `backend/tests/fixtures/`。
- 真實來源另有 `check-sources` 煙霧測試，部署後每日由健康檢查執行。

## 執行
```bash
cd backend && python -m pytest -q        # 全部
python -m pytest -q tests/test_pipeline.py -k safe_mode
```

## 殘留工作對帳（2026-11-05，`test_reconciliation.py` 27 項；全套 180 passed）
| 測試 | 驗證 |
|---|---|
| 程序被砍後工作維持 RUNNING，擋住該窗；紀錄後放行，`job_runs` 列不變 | 不偽裝結案 |
| 證據涵蓋 8 組資料，且驗證本身不寫入 | 唯讀 |
| 改動一列、缺一組資料 → `DATA_INCOMPLETE`，不放行 | 依證據判定 |
| `job_reconciliations` 的 UPDATE、DELETE、TRUNCATE 都被拒絕 | 只能新增 |
| 非 RUNNING、未逾時、無理由都拒絕 | 防止誤用 |
| 已對帳的日期又出現新殘留工作 → 仍是缺口 | 只認該工作 |
| `technical_ready_through` 停在第一個問題日之前；其他缺口時為 None | 截止日邏輯 |
| 檢查截止日往後移，不取消較早視窗；超過已檢查視窗拒絕（回歸） | fail closed |
| 排程遭部署中斷 → 殘留 RUNNING → 資料完整但未對帳：含該日的回測不可用，紀錄後才可用 | 端到端 |
| 輸出寫入範圍、重複、遺漏；少一列即 DATA_INCOMPLETE | 查核內容 |
| 逐列結果涵蓋每一列並含兩邊雜湊 | 比對可追溯 |
| ledger 偵測修改、刪除、調換；壞掉的鏈拒絕續寫 | 雜湊鏈 |
| 只有 ledger、沒有資料庫紀錄時不放行 | 不把檔案當正式紀錄 |
| 同一份證據不能記錄兩次；不完整的證據不放行 | 資料表限制 |
| 重複 entry_id、不合法狀態與結果 | ledger 規則 |
| 對帳不改任何可用時間；18:00 決策讀不到 19:00 的價格，也不受 20:00 才知道的品質問題影響 | known_at |

## 部署安全修正（2026-11-05，`test_schema_guard.py` 15 項；全套 153 passed）
| 測試 | 驗證 |
|---|---|
| 版本相符通過，0003／0004 或空資料庫拒絕且不變更版本 | 不會靜默升級 |
| `scheduler`、`api`、`update-daily`、`sync-securities`、`backtest` 在舊版本都拒絕啟動 | 守門覆蓋服務與資料庫指令 |
| `init-db` 沒有 `--apply-migrations` 就拒絕 | migration 必須明確 |
| 無紀錄時允許 downgrade；人工品質問題或回測紀錄存在時拒絕 | 回復政策 |
| `table-audit` 涵蓋全部資料表，一個欄位值改變就偵測到 | 不只比筆數 |
| 新增欄位／新表後仍以舊欄位比較 | 升級前後可比 |
| `/api/health` 顯示 commit 與 schema | 部署狀態可見 |

**只在演練驗證、無單元測試**：PowerShell 腳本（`start`、`migrate`、`restore`、`backup`、`build-release`）與 compose 設定。演練曾抓到單元測試抓不到的腳本錯誤，所以腳本改動後必須重跑沙箱演練。

## PHASE 1 缺口修正（2026-11-02，`test_gap_fixes.py` 10 項）
2026-11-03 Docker：**107 passed**。
| 測試 | 驗證內容 |
|---|---|
| `test_corporate_event_parsers_real_payloads` | 真實回應：TPEx 除權息、上市/上櫃減資、面額變更、ETF 分割/反分割 |
| `test_restriction_parsers_real_payloads` | 真實回應：處置（上市/上櫃，略過「本日無處置資料」）、全額交割＋分盤、chtm 四種旗標、暫停交易 |
| `test_mops_history_parsers_real_payloads` | 真實回應：台積電 2019Q1 營收/EPS/總資產、銀行營收、電子文件上傳時間（精確到秒） |
| `test_tpex_ex_rights_fixes_prev_close_adjustment_and_anomaly` | **G4 回歸**：未接上櫃除權息時出現 >20% 異常；接入後前收＝參考價、還原因子正確、異常改判 CORPORATE_ACTION 且不阻擋 |
| `test_ex_date_on_closed_day_applies_to_next_trading_day` | 除權息日遇休市（颱風）→ 套用到下一交易日 |
| `test_capital_reduction_and_par_change_events_adjust_history` | **G8**：減資參考價使歷史價格還原因子＝2 |
| `test_restrictions_exclude_from_universe_point_in_time` | **G6**：處置公布當晚起排除、公布前不排除、結束後恢復；全額交割只影響當日 |
| `test_financial_history_publication_time_gates_backtest_access` | **G7**：無公告時間者永遠不回傳；公告前 1 秒不可見、公告當下可見 |
| `test_unexplained_move_becomes_blocking_error_new_listing_does_not` | **G13**：未解釋→ERROR＋阻擋 120 天；新上市前五日→不阻擋；ETF→阻擋 |
| `test_integrity_reports_coverage_and_quality_separately` | integrity 分開呈現覆蓋完整度、資料品質、backtest_ready；不再有單一 Complete |

## PHASE 2 第二輪審查修正（2026-11-04，全套 138 passed）
| 測試 | 驗證內容 |
|---|---|
| `test_blocked_securities_needs_an_explicit_aware_known_at` | **#1** known_at 必填且須帶時區 |
| `test_restriction_announced_after_the_open_cannot_block_that_open` | **#1** T+1 18:00 公告的處置不阻止 T+1 開盤成交 |
| `test_restriction_known_at_0800_blocks_the_open_fill`（2 組） | **#1** T+1 08:00 已知的全額交割、停止交易阻止成交 |
| `test_anomaly_found_after_as_of_cannot_change_that_backtest_but_flags_stored_runs` | **#2** 事後發現不改歷史股票池與重跑結果；既有回測標 NEEDS_RERUN；指紋改變；紀錄不動 |
| `test_rule_issue_is_effective_from_its_check_time_only` | **#2** 規則問題 17:45 才生效，09:00 不生效 |
| `test_window_boundary_does_not_move_the_rebalance_calendar`（週中、月中） | **#3** 切分與未切分的再平衡日、成交、每日權益相同 |
| `test_benchmark_is_compared_only_inside_its_market_scope` | **#4** 含上櫃時不算 excess；限定上市才可比較；寫入 DB |
| `test_market_scope_filters_the_universe` | **#4** markets 限制股票池 |

## PHASE 2 審查修正（2026-11-04，`test_backtest.py` 共 20 項；當時全套 128 passed）
| 測試 | 驗證內容 |
|---|---|
| `test_fill_day_volume_never_changes_the_open_fill` | **#1** T+1 全日成交量改為 0／1／1,000 萬，T+1 開盤成交不變 |
| `test_volume_participation_cap_uses_history_known_at_decision` | **#1** 上限＝決策日前 20 日均量 × 5% |
| `test_engine_fails_closed_without_explicit_readiness` | **#2** 缺 data_readiness、false、"true"、None、UNREVIEWED、覆蓋不完整、缺欄位 → 全部拒絕 |
| `test_untradable_holding_is_never_exited_from_hindsight_and_run_is_unusable` | **#3** 行情中斷不會自動出場；凍結並標示不可用 |
| `test_dividend_mode_and_benchmark_are_recorded_and_never_mixed` | **#4** 股利模式與基準寫入 DB；只有價格指數時不計超額報酬；不支援的模式會報錯 |
| `test_walk_forward_and_oos_end_to_end`（加強） | **#5** 每段期初＝前段期末；總期末＝最後一段；成本＝各段加總；中間段不評價 |
| `test_data_fingerprint_changes_when_one_historical_value_changes` | **#6** 改一筆價格只改該月雜湊；改限制也會改變指紋 |
| `test_corporate_action_published_after_the_period_cannot_change_results` | **#7** 期後才公開的事件不影響結果；公開後才套用 |

## PHASE 2 技術面回測（`test_backtest.py` 第 1 版 15 項）
| 測試 | 驗證內容 |
|---|---|
| `test_known_answer_round_trip_with_taiwan_costs` | **手算對答案**：買 5,000 股 @100（手續費 712）、賣 @110（手續費 783、證交稅 1,650），淨損益 46,855 |
| `test_slippage_tiers_move_price_against_us_and_respect_ticks` | 滑價分級、跳動點、不超過漲跌停、最低手續費、整張 |
| `test_limit_up_at_open_blocks_buy_and_limit_down_blocks_sell` | 開盤漲停買不到；開盤跌停賣不掉並隔日重試 |
| `test_volume_participation_cap_and_board_lots` | 成交量 5% 上限部分成交、整張 |
| `test_restricted_or_ineligible_stocks_are_never_bought` | 處置股不在股票池；成交日全額交割不得新買 |
| `test_delisted_holding_is_liquidated_at_last_close` | 下市持股以最後收盤出場 |
| `test_cash_dividend_preserves_value_through_ex_date` | 除息日權益不出現假損失 |
| `test_dataview_never_sees_future_or_unpublished_rows` | 未來列、尚未公布列不可見；還原價以決策日重定基準 |
| `test_future_data_cannot_change_past_results` | **竄改截止日後所有價格，截止日前回測結果雜湊不變** |
| `test_fundamentals_are_refused_in_technical_backtests` | 財報存取與 allow_fundamentals 皆被拒 |
| `test_records_are_append_only_reproducible_and_versioned` | 兩次執行雜湊相同；紀錄 UPDATE/DELETE 被觸發器拒絕；同版本參數不可改 |
| `test_chronological_split_and_walk_forward_windows_never_look_back` | 時間切分與視窗不重疊、訓練早於測試 |
| `test_walk_forward_and_oos_end_to_end` | Walk-forward 與樣本外完整流程與紀錄 |
| `test_metrics_known_values_and_losers_counted` | 回撤、勝率（含虧損與打平）、期望值、Profit factor 已知答案 |
| `test_baselines_run_and_cash_baseline_is_flat` | 現金基準恆等；等權基準只買股票池內股票且有成本 |

## PHASE 0/1 測試清單（目前 75 項，全部通過）
2026-11-01 在本機 Docker 執行：**97 passed**（`scripts\test.ps1`，29.6 秒）。

| 檔案 | 驗證內容 |
|---|---|
| `test_rules_parsing_pit.py` | 數字/民國日期/漲跌符號解析；跳動點 11 個邊界；漲跌停 6 例（含跨跳動點級距）；手續費最低 20 元；證交稅三種稅率；營收與財報 available_at（含 Q4 跨年） |
| `test_indicators.py` | RSI 對照 Wilder 參考序列；KD、MACD 對照獨立迴圈實作；布林對照 numpy；ATR；**因果性：加上未來 K 棒不改變過去指標值**；量比不含當日 |
| `test_sources.py` | TWSE 行情（新格式、舊 fields9 格式、無資料日）、指數漲跌正負號、停牌列；T86（外資欄位不誤抓外資自營商）；融資券（略過摘要表）；本益比 "-"；除權息；休市日（最後交易日不是休市）；TPEx 行情新舊格式、法人 24 欄、融資券、本益比；ISIN Big5；MOPS 營收/損益/資產負債/歷史 HTML；MIS 延遲秒數 |
| `test_db_audit.py` | 模擬限定 CHECK；決策只能新增（UPDATE/DELETE/TRUNCATE 皆拒絕）；雜湊鏈連續；**繞過觸發器竄改可被雜湊驗證偵測**；委託理由不可改但狀態可推進；策略版本參數不可改不可刪；原始回應內容不可改 |
| `test_pipeline.py` | 單日更新（10 檔、法人、融資券、本益比、指數、行事曆、available_at）；原始回應 sha256 可驗證；休市日/週末略過；重跑冪等；100 日回補 → 昨收、漲跌停、除息參考價、還原因子、除息日不誤報、MA60 暖機、MA5 數值；股票池排除原因；**股票池無未來資料**；行情 500 → 安全模式 → 隔日恢復；**回應日期不符被拒**；筆數驟減 → 安全模式；OHLC 錯誤被標記；**中途消失（下市）股票保留歷史** |
| `test_local_ops.py`（9 項，2026-10-31 新增，2026-11-01 Docker 內通過） | 全量回補完成並存進度；**中斷（KeyboardInterrupt/SIGTERM）後標記 INTERRUPTED 並從中斷處續傳**、天數不重複計算；缺資料月份 PARTIAL、重跑只抓缺的資料集、DONE 月份完全跳過；**安全警示頁 → 冷卻（900s、1800s）→ 重試當日成功**；MOPS 月營收階段：不足 100 筆標 FEW 並於下次重抓；原始回應磁碟副本與 DB 內容/sha256 一致；健康檢查判定 OK/EMPTY/BLOCKED/HTTP_ERROR/UNREACHABLE 並存檔；完整性報告的筆數、缺日、sha256 抽驗、可重跑日 |
| `test_api_scheduler.py` | API 端到端（health、stocks、prices 原始/還原、indicators、coverage、sources、jobs、institutional、404）；**重啟補跑**（只補缺的日子、第二次不重跑）；排程工作註冊 |

## 本機部署驗收（PHASE 1 條件式驗收的驗收條件）
執行：`scripts\test.ps1`（拋棄式 tmpfs 資料庫 `testdb`，不碰正式資料）。

證據檔：`evidence/2026-10-31_home_ip/`、`evidence/2026-11-01_local_deploy/`。

| # | 驗收項目 | 方法 | 狀態（2026-11-01） |
|---|---|---|---|
| A1 | 全部自動化測試通過 | `scripts\test.ps1` | ✅ 97 passed |
| A2 | 容器重建不遺失資料 | `stop.ps1 -Remove`（容器 0 個）→ `start.ps1`，比對筆數與最大 sha256 | ✅ securities 54,842 / daily_prices 12,024 / raw_payloads 53 / raw 檔 53 個，前後一致 |
| A3 | 備份可還原 | `backup.ps1 -Verify` + `restore.ps1 -Force`（先自動做 pre_restore 備份） | ✅ 還原前後筆數一致、22 個稽核觸發器仍在 |
| A4 | 來源健康檢查 | `health.ps1` | ✅ 28/28 OK（TWSE 含 2019、TPEx 含 2019、OpenAPI、ISIN 上市 41,119／上櫃 13,723 筆、MOPS 歷史月營收、MIS） |
| A5 | MOPS 歷史月營收（家用 IP） | 8 個月份頁面實抓 + 本專案解析器 | ✅ 全部 200、748～997 筆 |
| A6 | 小批次回補 | `backfill-full 2019-01-02～01-11`（smoke 進度紀錄）+ 完整性報告 | ✅ 8/8 交易日、法人/融資券/本益比 0 缺日、月營收 2/2；抽驗 2330 2019-01-02 收盤 219.5、2019-01 營收 78,093,827 千元 |
| A7 | 全量回補可中斷續傳 | 真實 Docker：獨立資料庫 `aqt_a7` 回補 2019-01，跑到第 8 天 `docker stop`，再 `docker start` | ✅ 2026-11-02：SIGTERM 1 秒內停止並記錄 INTERRUPTED；續傳不重抓已完成日；行情、法人逐日與正式庫一致；原始回應 161/171 位元組相同，其餘 10 筆 T86 僅列順序不同（`evidence/2026-11-02_gap_fixes/A7_interrupt_resume.md`） |
| A8 | 全量回補完成報告 | `backfill.ps1 report` | ✅ 2026-11-02：Complete=True；2019–2026 上市/上櫃各年已知交易日 100% 有行情（共 1,899 日），法人/融資券/本益比 0 缺日，月營收 93/93 月×2 市場，可重跑日 0，raw sha256 抽驗 0 不符 |

## 尚未能測
- 長時間回補效能（待 A8）。

## 後續階段測試重點
- PHASE 2：已知答案回測（單一股票、固定訊號，手算損益）；洩漏偵測（把未來資料打亂，績效不得改變）；成本敏感度。
- PHASE 3：資金守恆（現金 + 持倉成本 + 已實現 − 成本 = 初始本金 + 損益）；每個使用者設定改變行為；漲跌停無法成交；委託 ≠ 成交；T+2 交割；安全模式拒單。
- PHASE 4：一個完整交易日模擬（含「不交易」）；Claude 回應異常時退回保守行為；預算上限。
- PHASE 5：Playwright E2E、手機版面、無資料狀態。
- PHASE 7：重啟、資料中斷、時鐘跳動、長時間運作（20 交易日）。
