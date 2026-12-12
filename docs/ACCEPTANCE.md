# 驗收紀錄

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
