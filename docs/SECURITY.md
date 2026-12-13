# 資安設計與驗證

ScopeGuard 以同源 Django Session 提供本機展示。Django 與 Vue 預覽均綁定回圈位址供驗收。Vue 經 Vite 同源代理存取 Django，瀏覽器可從同一來源進入 Vue 與 Swagger。Swagger UI 的固定版本資源由 jsDelivr 載入，schema 與所有業務請求留在本機來源，Swagger 的站外 schema 驗證器已停用。以下證據來自 2026-12-13 的本機測試與兩個獨立 Chrome 工作階段。

## SEC-01 物件層級授權

知道另一個帳號的資源 id 就能嘗試直接讀寫，因此基準、評估與決策都需要依登入者取得。清單依擁有者篩選，專案與變更的讀取及寫入皆從本人可見的資料起查。引用基準時，服務只接受同一專案的基準。外人資源與不存在的資源回相同的 404。

**初版結果。** 九個操作對未登入請求均回 403。兩帳號測試確認，外人資源與不存在資源的七種操作回應完全相同。跨專案、跨帳號或不存在的基準回相同欄位錯誤 400，資料庫未新增評估。Chrome 帳號 B 的清單為空，對 A 的專案、變更明細、建立變更與決策各得到 404。Vue 建置版複驗也通過，B 直達 A 的詳情、變更清單與摘要均回 404。B 從同源 Swagger 嘗試建立變更及提交決策同樣回 404。A 的評估筆數、既有決策與摘要均保留。[權限測試](../backend/scopeguard/tests/test_security.py)

**維護功能。** 新增基準以及修改、刪除基準或待決評估，缺少登入時回 403，使用另一個帳號時回 404。新增時依登入者及網址查找專案，傳入額外欄位回 400。修改或刪除基準時，網址中的專案及項目必須相符。瀏覽器換到 B 後，直接開啟 A 的專案回 404。[基準維護測試](../backend/scopeguard/tests/test_baseline_maintenance.py) · [權限測試](../backend/scopeguard/tests/test_security.py)

## SEC-02 可寫欄位與結果完整性

若 API 直接採用請求中的金額或狀態，使用者就可能改變報價或繞過決策規則。可寫欄位由輸入 serializer 明確列出。擁有者由 Session 取得，金額、範圍分類、費率快照及時間由後端產生。只允許透過決策操作寫入終態，並以單次資料庫條件更新同時保存狀態與決策時間。

**實際結果。** 送入擁有者、金額、費率快照、分類、狀態或未知欄位，API 回 400，資料筆數與保存值維持原值。待決評估的 PATCH 只接受可寫欄位，沿用原費率快照計價。已決策評估拒絕修改及刪除並回 409。基準修改或刪除前會在交易內檢查引用，刪除也須保留最後一項。兩條獨立 SQLite 連線實測決策先完成時保留原紀錄，刪除先完成時後續決策回 404。並行編輯後完成的決策回傳資料庫中已保存的報價。[欄位測試](../backend/scopeguard/tests/test_security.py) · [決策測試](../backend/scopeguard/tests/test_decisions.py)

## SEC-03 輸入與顯示

自由文字可能包含會影響查詢或頁面解讀的字元。查詢使用 Django ORM，字串長度與欄位型別在 API 邊界驗證。JSON 解析器拒絕無法編碼為 UTF-8 的內容。Swagger 以文字呈現 JSON 回應，Vue 以模板文字插值顯示使用者輸入。

**實際結果。** 測試將含 HTML 標記及引號的虛構文字寫入評估，從資料庫與 JSON 讀回內容一致。無效 Unicode 欄名或欄值回格式一致的 400，資料筆數不變。Chrome 中實際讀取含標記的評估，Swagger 回應區與 Vue 變更卡片都可讀到標記字串，DOM 中沒有由該字串產生的元素。[輸入與顯示測試](../backend/scopeguard/tests/test_security.py) · [瀏覽器驗收](ACCEPTANCE.md)

## SEC-04 Session、CSRF 與本機機密

瀏覽器可能帶著登入 Session 發出由第三方頁面觸發的寫入。簽署金鑰或密碼若進入版本庫，也可能被其他人取得。Django 登入表單啟用 CSRF 檢查。DRF 在已登入的寫入操作檢查 CSRF 權杖，登入時會輪替權杖。Vue 的同源寫入會從 `csrftoken` cookie 取得當前權杖並傳入 `X-CSRFToken`，Vite 代理保留原始 Host 供 Django 核對 Origin。簽署金鑰與示範密碼透過環境提供，Django 將密碼雜湊後保存。`.env.example` 只有空白設定值，本機環境檔及資料庫由 Git 忽略。

**實際結果。** 登入缺少 CSRF 權杖回 403，有效權杖登入成功。建立專案、新增基準、建立評估、修改及刪除待決評估與決策均以缺少、舊有及有效權杖對照驗證，前兩者各回 403，有效者可依 API 規則完成寫入。檢查確認範例檔五個設定值均為空，`.env`、`.env.local` 與本機 SQLite 檔由 Git 忽略。驗收使用臨時憑證，紀錄只保留狀態碼與業務結果。[設定範例](../.env.example) · [忽略規則](../.gitignore) · [CSRF 測試](../backend/scopeguard/tests/test_security.py)

**登出。** `POST /api/v1/session/logout/` 檢查 Session 與 CSRF，成功回 204 並移除目前的 Session。未登入、缺少權杖及舊權杖回 403；已登入時直接 GET 回 405。無效請求不會結束現有工作階段。Chrome 實測登出後受保護請求回 403，原帳號的延遲請求不會恢復舊畫面，另一個工作階段維持登入。[登出與 CSRF 測試](../backend/scopeguard/tests/test_security.py) · [瀏覽器結果](ACCEPTANCE.md#基準評估維護與登出)

## 使用界線

本機開發伺服器啟用除錯模式，使用 HTTP。SEC-03 的瀏覽器證據涵蓋 Swagger 的 JSON 與 Vue 變更卡片的文字顯示。正式部署、HTTPS／TLS 設定與其他瀏覽器驗證為 **NOT RUN**。SQLite 是唯一實測的資料庫，MySQL 為 **NOT RUN**。
