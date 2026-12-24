# 事故紀錄：共用測試資料庫造成 deadlock（2026-11-07 約 01:48–01:55，台北時間）

**範圍：只有拋棄式測試資料庫與測試容器。沒有碰正式資料庫，沒有跑任何 migration，正式的 `aqt-db-1`、`aqt-api-1`、`aqt-scheduler-1` 沒有被停止、重啟或重建（容器 ID 與啟動時間在事故前後、以及後續所有隔離測試前後都相同，見 `prod_containers_before.txt`、`prod_containers_after.txt`）。**

## 發生了什麼
1. 我在背景啟動 PIT 分支的五個種子矩陣（`seed_runs_v6`，第一次嘗試，PIT 工作樹，`seeds_pit.sh`）。
2. 該矩陣仍在跑第一個種子時，我在整合工作樹（`E:/aqt-integ-pit2`）另外執行 `docker compose --profile test run … pytest`，想先試新的整合測試。
3. `docker-compose.yml` 最上面有 `name: aqt`，所以不論從哪個資料夾執行，兩個執行都屬於同一個 compose 專案 `aqt`，**共用同一個測試資料庫容器 `aqt-testdb-1`**。每次測試開頭的 `DROP SCHEMA public CASCADE; CREATE SCHEMA public;` 因此互相打架，出現 PostgreSQL `DeadlockDetected`：
   - `Process 717 waits for AccessExclusiveLock on relation 67357 …; blocked by process 715. Process 715 waits for RowShareLock on relation 67265 …; blocked by process 717.`
   - 另有 `731/728`、`733/728` 兩組同樣的 deadlock，全部來自 `[SQL: DROP SCHEMA public CASCADE; CREATE SCHEMA public;]`。
   （以上是當時終端機輸出的摘錄；原始輸出沒有另外保存，見下面「證據的缺口」。）
4. 正在背景跑的那一輪因此被污染，不可用。

## 我做的清理（只動測試用的東西）
| 動作 | 對象 |
|---|---|
| 停止背景腳本 | 三個 `bash.exe` 程序（PID 3908、31660、1964），它們執行的是 `seeds_pit.sh` |
| 停止並移除測試執行容器 | `aqt-test-run-65b8d71965ca`（`docker stop` ＋ `docker rm -f`，只針對名稱符合 `aqt-test-run` 的容器） |
| 移除測試資料庫容器 | `docker compose -p aqt --profile test rm -sf testdb`（只指名服務 `testdb`；注意這個指令使用的專案名稱 `aqt` 與正式專案相同，**這是我該避免的**：它只作用於 `testdb` 服務，事後 `docker ps` 確認 `aqt-db-1`、`aqt-api-1`、`aqt-scheduler-1` 仍在） |
| 刪除被污染的輸出 | 刪除了該輪的輸出資料夾 `seed_runs_v6`（第一次嘗試），重新建立後循序重跑 |

## 證據的缺口（誠實說明）
- 被污染那一輪的原始輸出我**刪掉了**，沒有先留一份。你要求保留事故證據；現在留得住的只有這份根據當時終端機輸出與我的操作紀錄寫成的敘述。這是我的疏失。
- 之後我的作法：任何失敗或被污染的輸出都不刪，改名保留。

## 根因與修正
- **根因**：`name: aqt` 讓所有 compose 呼叫共用同一個專案，而我平行啟動了兩個會 `DROP SCHEMA` 的測試。
- **修正**：從那次起每一個種子、每一個目標（PIT、整合）、每一次最小重現都用自己的 compose 專案（`-p aqtiso-<目標>-<種子>`），所以各有自己的 `…-testdb-1` 容器、網路與測試執行容器；命令列的 `-p` 優先於檔案裡的 `name: aqt`。跑完用該專案的 `down` 移除。沒有任何命令再指名專案 `aqt`。證據：`seed_runs_v7/seed_matrix_*.txt` 逐次記錄專案名稱、該專案的資料庫容器名稱／ID／建立時間，以及 `down` 之後專案內剩下的容器數（必須是 0）。
- **正式容器未受影響的證據**：`prod_containers_before.txt`（隔離測試開始前）與 `prod_containers_after.txt`（全部結束後）逐位元比較容器 ID、啟動時間、重啟次數、映像；獨立 verifier 也會當場用唯讀的 `docker inspect` 再比一次。
