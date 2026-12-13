# 驗收紀錄

## 基準評估維護與登出

2026-12-13（台北時間）在 Windows 使用 Chrome 159.0.8154.58、Node.js 26.13.1 和 Vite 建置版驗證。以全新的專用 SQLite 執行 migration 及示範資料初始化，在兩個獨立瀏覽器設定檔測試。[本機啟動步驟](../README.md)

| 操作 | 實際結果 | 結果 |
|---|---|---|
| 後端測試、migration 檢查、OpenAPI 與 Vue 建置 | `manage.py test --noinput` 共 65 項通過。migration 回 `No changes detected`。OpenAPI 有 15 個 HTTP 操作，驗證零警告。 `npm.cmd run build` 成功。 | PASS |
| 用 Vue 建立專案並維護基準 | 建立回 201。編輯未被引用的基準回 200，刷新仍有新標題。確認刪除回 204，最後一項保留並顯示限制。已被引用的基準保持唯讀，兩個分頁發生引用衝突時回 409 並重讀。 | PASS |
| 在既有專案補登原始基準 | 取消及空白標題未送出請求。只填空格回 400 並保留說明。修正後回 201，重新整理仍有新舊基準及已接受的摘要 NT$6,000／240 分鐘。新項目可供釐清評估選取，被引用後具有基準保護。 | PASS |
| 修改待決評估及接受 | 由 180 改為 240 分鐘回 200，刷新仍顯示 NT$6,000。接受後摘要為 NT$6,000／240 分鐘，卡片顯示決策且保持唯讀。後端另驗證現行費率 NT$2,000 時仍採原快照 NT$1,500。 | PASS |
| 取消與確認刪除待決評估 | 取消未送出 DELETE。確認回 204，刷新後紀錄仍已移除，基準沒有其他引用時恢復可用操作。已接受的追加摘要保持原值。 | PASS |
| 同時刪除與決策 | 兩條 SQLite 連線驗證刪除先完成時，刪除及決策分別回 204、404，摘要為零。決策先完成時，刪除及決策分別回 409、200，已接受紀錄及摘要保留。Vue 舊分頁遇到 409 時重讀終態。 | PASS |
| 從 Vue 頁首登出 | POST 回 204，先前已取得成功狀態但延遲送達的詳情請求被中止。刷新後受保護請求回 403，返回仍是登入畫面。模擬登出網路失敗時顯示重試提示，畫面保留。 | PASS |
| 獨立工作階段與換帳號 | 另一個 A 的瀏覽器工作階段仍可用。在原瀏覽器登入 B 後，只看得到 B 的專案，直達 A 的專案回 404。 | PASS |

瀏覽器整合流程沒有 JavaScript 例外。驗證結束後關閉專用伺服器及瀏覽器，並清理測試資料。其他瀏覽器、正式部署與 MySQL 維持 **NOT RUN**。

## MVP 初版結果

2026-12-13（台北時間）在 Windows 及 PowerShell 7 建立全新 Python 3.12.10 venv，從鎖定清單安裝 Django 5.2.20、DRF 3.18.3、drf-spectacular 0.30.0 與其相依。資料庫使用全新的 SQLite 3.49.1 檔案。瀏覽器驗收使用 Playwright 控制 Chrome 159.0.8154.58，在兩個獨立工作階段透過 Swagger 的 **Try it out** 和 **Execute** 操作。[本機啟動步驟](../README.md)

**PASS** 表示已執行且結果符合預期。**FAIL** 表示實際結果不符。**NOT RUN** 表示尚未執行。

## 環境、測試與 schema

| 操作 | 預期 | 實際 | 結果 |
|---|---|---|---|
| `python -m venv`、`pip install -r backend/requirements.txt`、`pip check` | 全新環境可重裝且無相依衝突 | 15 個鎖定套件安裝完成，`No broken requirements found.` | PASS |
| `python manage.py migrate --noinput` | SQLite 空白資料庫可套用初始 migration | 遷移結束碼 0，示範建立與後續 API 使用同一個新資料庫成功 | PASS |
| 連跑兩次 `python manage.py seed_demo` | 兩個一般帳號、一個電商專案、三個基準與三筆變更 | 首次建立成功，第二次保留既有資料。瀏覽器核對 A 只有一個專案，B 清單為空，原專案的三項基準與三筆變更都在。另有 `test_initial_seed_and_rerun_have_stable_accounts_and_quotes` 與 `test_rerun_keeps_decisions_passwords_and_unrelated_data` | PASS |
| `python manage.py test --noinput` | 完整測試通過 | Ran 46 tests，OK。系統檢查 0 個問題 | PASS |
| `python manage.py spectacular --validate --fail-on-warn` | 驗證九個 HTTP 操作的輸入輸出及錯誤 | 結束碼 0，Swagger 成功載入九個操作 | PASS |

## 從登入到摘要

| 步驟 | 預期 | Chrome 實際結果 | 結果 |
|---|---|---|---|
| A 開啟 `/api/docs/` 並登入 | 導向登入頁，成功後回 Swagger | 302 導向有 CSRF 保護的登入表單。登入後 Swagger 與 schema 均回 200 | PASS |
| 讀取既有示範專案 | 時薪 NT$1,500。三項基準、三筆 PENDING 變更及零摘要 | 專案 id 1，基準為 Email 與密碼登入、商品列表與搜尋、訂單列表。三筆報價為 NT$0、NT$6,000、NT$4,500。摘要為 0 元／0 分鐘 | PASS |
| 建立含基準的新專案 | 回 201 與專案及基準 id | 回 201，專案 id 2，連同三項原始基準保存 | PASS |
| 在新專案登記三筆變更 | 三筆均為 PENDING，摘要仍為零 | 回 201 三次，id 4／5／6。釐清為 IN_SCOPE、0 分鐘、0 元。OAuth 為 OUT_OF_SCOPE、240 分鐘、NT$6,000。Excel 為 OUT_OF_SCOPE、180 分鐘、NT$4,500。三筆快照皆為 NT$1,500，摘要為 0 元／0 分鐘 | PASS |
| 接受 Excel、拒絕 OAuth、接受釐清 | 各回 200，僅加總已接受的追加項 | 三筆均回 200 並保存決策時間。摘要為 **NT$4,500／180 分鐘** | PASS |
| 重送 Excel 決策 | 回 409，原決策與時間保留 | 回 409 `decision_conflict`。重讀仍為 ACCEPTED，時間與成功回應相同 | PASS |
| B 用另一工作階段登入並操作 A 的資料 | 清單不含 A 的專案，越權讀寫回 404 | B 清單為空。讀專案、讀變更、建立變更及決策各回 404 `not_found`。A 重讀仍有原本三筆，Excel 的決策狀態與時間保持原值，摘要維持 NT$4,500／180 分鐘 | PASS |
| 檢查含標記及引號的 Excel 描述 | 字串以文字顯示，頁面不建立標記中的元素 | JSON 讀回值等於輸入。Swagger 回應區可讀到 `<strong` 的字面文字，DOM 中沒有該虛構標記所指定的元素 | PASS |

驗收完成後已關閉伺服器並清理獨立驗收資料庫。Chrome 以外瀏覽器與 MySQL **NOT RUN**。

## Vue 交付版回歸

同日以 Node.js 26.13.1、Vue 3.5.47 與 Vite 8.4.2 執行 `npm ci` 及 `npm run build`。Chrome 從 Vite 預覽載入 `dist` 的編譯資產，Django 使用獨立的空白 SQLite 檔案。後端 `manage.py check` 回報 0 個問題，`makemigrations --check --dry-run` 回報無變更，46 個測試通過，OpenAPI 驗證零警告。

| 操作 | 預期 | Chrome 實際結果 | 結果 |
|---|---|---|---|
| 由 Vue 前往 Django 登入，再返回專案清單 | 匿名不能讀清單，登入後同源讀取成功 | 匿名清單 403，登入 302，登入後的清單 200 | PASS |
| A 建立專案與三項基準 | 無效輸入可更正，合法寫入一次保存 | 空白名稱回 400，表單可更正。建立回 201，專案 id 2，三項基準可讀回 | PASS |
| 登記四筆變更 | 釐清、修改與新增依後端規則計價，未決前摘要為零 | 四筆皆回 201，id 4／5／6／7。報價為 NT$0／6,000／4,500／750，費率快照皆為 NT$1,500。摘要 0 元／0 分鐘 | PASS |
| 接受 Excel、拒絕 OAuth、接受釐清，保留修改項待決 | 摘要只納入已接受的追加項 | 三個決策回 200，摘要為 **NT$4,500／180 分鐘**。在舊分頁送相反決策回 409，Vue 重新讀取並顯示已保存的終態與時間 | PASS |
| B 讀清單、開 A 的詳情，再從同源 Swagger 嘗試讀寫 | 清單隔離，外人讀寫回 404 | B 清單為空，Vue 專案詳情、變更清單與摘要均回 404。Swagger 讀取變更、建立變更、提交決策均回 404。A 重讀仍有四筆評估，Excel 決策時間與金額摘要不變 | PASS |
| Vue 顯示含標記及引號的文字，檢查不同寬度 | 以文字顯示，各寬度無水平溢出 | 評估描述保留標記的字面值，DOM 未新增該元素。320、768、1024、1440 px 無水平溢出。驗證 400、更正後提交及權限錯誤畫面 | PASS |

另以瀏覽器測試控制特定回應時間，驗證決策送出後離開再返回專案，畫面仍會重新讀取成功決策。在決策請求模擬 CSRF 403，確認 Vue 保留專案畫面與該筆待決狀態，並提示重新登入。兩個驗收伺服器與專用資料庫已清理。

## 正常情境

| 預期 | 實際與驗證方式 | 結果 |
|---|---|---|
| 建立專案及原始需求 | 回 201 且持久化專案與基準 id，清單及詳情可讀回。 `test_create_returns_saved_baseline_and_all_read_paths` | PASS |
| 釐清為 IN_SCOPE、費用為零 | 保存 IN_SCOPE、0 分鐘、0 元並從明細讀回。 `test_three_types_and_persisted_results` | PASS |
| 新增需求為 OUT_OF_SCOPE | 保存 OUT_OF_SCOPE 與 PENDING。 `test_three_types_and_persisted_results` | PASS |
| 180 分鐘、時薪 NT$1,500 得 NT$4,500 | 回應與資料庫的快照和費用一致。 `test_three_types_and_persisted_results` | PASS |
| PENDING 可轉為 ACCEPTED | 回 200，保存 ACCEPTED 與決策時間。 `test_accept_and_reject_record_a_single_decision` | PASS |
| PENDING 可轉為 REJECTED | 回 200，保存 REJECTED 與決策時間。 `test_accept_and_reject_record_a_single_decision` | PASS |
| 摘要只計已接受的追加項 | 混入未接受、約定範圍內與其他專案的紀錄仍只得到 NT$4,500／180 分鐘。 `test_empty_summary_and_exclusion_of_other_statuses_and_projects` | PASS |
| 費率變更保留原報價 | 原快照及費用不變，新評估使用新費率，摘要依已保存金額加總。 `test_rounding_and_snapshot_after_rate_changes`、`test_summary_sums_stored_rounded_fees_and_zero_fee_minutes` | PASS |

## 異常情境

| 預期 | 實際與驗證方式 | 結果 |
|---|---|---|
| 拒絕負數工時 | 回 400，無新評估。 `test_invalid_type_link_and_minutes_leave_no_row` | PASS |
| 拒絕非法費率 | 費率 0、負值或超出上限回 400，專案及基準均未建立。 `test_invalid_inputs_never_leave_a_project_or_items` | PASS |
| 拒絕非法變更類型 | 未知類型回 400，無新評估。 `test_invalid_type_link_and_minutes_leave_no_row` | PASS |
| 拒絕跨專案的基準 | 回欄位錯誤 400，無新評估。 `test_cross_project_or_nonexistent_item_returns_same_field_error` | PASS |
| 拒絕缺少必要關聯 | 釐清或修改缺少基準回 400，無新評估。 `test_invalid_type_link_and_minutes_leave_no_row` | PASS |
| 拒絕追加需求的零工時 | 新增或修改額外工時填 0 回 400，無新評估。 `test_invalid_type_link_and_minutes_leave_no_row` | PASS |
| 拒絕非法狀態轉換 | PENDING 或未知決策目標回 400，反轉終態回 409。 `test_only_accepted_or_rejected_status_is_writable`、`test_accept_and_reject_record_a_single_decision` | PASS |
| 拒絕重複決策 | 重送回 409，決策時間不變。 `test_accept_and_reject_record_a_single_decision` | PASS |
| 阻擋未登入者 | 九個操作均回 403，資料未被改寫。 `test_all_nine_api_operations_require_a_session` | PASS |
| 阻擋跨帳號存取 | 外人資源與不存在資源回相同 404，資料未被改寫。 `test_other_account_resources_and_missing_resources_have_identical_404s` | PASS |
| 阻擋指定後端計算金額 | 傳入費用、快照等禁止欄位回 400，既有評估金額維持 NT$4,500。 `test_protected_and_unknown_fields_are_rejected_before_writing` | PASS |

## 補充驗證

- 在專用檔案型 SQLite 中，兩個連線都讀到 PENDING 才發送相反決策。兩個回應為 200、409，資料庫狀態與決策時間符合成功方。 `test_opposite_decisions_on_independent_connections` 為 PASS。
- 工時與費率邊界包括 60,000 分鐘、時薪 NT$1,000,000、最高單筆 NT$1,000,000,000，以及半元上下的整元處理。 `test_rounding_and_snapshot_after_rate_changes` 為 PASS。
- SEC-01 至 SEC-04 的獨立防護、測試與瀏覽器證據見 [資安設計與驗證](SECURITY.md)。測試原始碼位於 [後端測試](../backend/scopeguard/tests/)。
