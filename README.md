# ScopeGuard

ScopeGuard 是為接案工程師與小型工作室設計的需求變更管理工具。使用者先記錄專案的原始約定，再為每筆變更登記理由與預估工時，以當時的費率評估追加費用，並追蹤內部的接受或拒絕決策。

## 從乾淨環境啟動

需要 Python 3.12、PowerShell 7.1 以上和瀏覽器。安裝相依需要存取 Python 與 npm 套件來源。Swagger UI 5.34.1 的瀏覽器資源由 jsDelivr 提供，API 與資料庫都在本機執行。[PowerShell 遮蔽輸入說明](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/read-host?view=powershell-7.5#-maskinput)

在產品版本庫根目錄開啟 PowerShell。以下命令會建立專用 Python 環境，接著進入後端目錄。

```powershell
python -m venv .venv
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r backend/requirements.txt
& $py -m pip check
Set-Location backend
```

在同一個終端機設定本機簽署金鑰與兩個示範密碼。輸入自選的示範密碼，終端機會遮蔽輸入。首次建置後的 seed 重跑會保留既有密碼及決策。

```powershell
$env:DJANGO_SECRET_KEY = & $py -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
$env:SCOPEGUARD_DEMO_PASSWORD_A = Read-Host '設定示範帳號 A 的密碼' -MaskInput
$env:SCOPEGUARD_DEMO_PASSWORD_B = Read-Host '設定示範帳號 B 的密碼' -MaskInput
& $py manage.py migrate --noinput
& $py manage.py seed_demo
& $py manage.py test --noinput
& $py manage.py runserver 127.0.0.1:8000
```

預設資料庫是 `backend/db.sqlite3`。要驗證全新安裝，可在 migration 前將 `SCOPEGUARD_DB_PATH` 指向一個新 SQLite 檔案的絕對路徑。測試使用獨立的 SQLite 資料庫。`.env.example` 列出環境變數的用途，這些設定由啟動程式的終端機提供。維持本機簽署金鑰可讓重啟前的 Session 繼續有效。

## 用 Vue 操作

前端需要 Node.js 20.19 以上的 20.x、22.13 以上的 22.x，或 23.5 以上。驗收使用 Node.js 26.13.1。保持 Django 在 `127.0.0.1:8000` 執行，從產品根目錄另開終端機。

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run build
npm.cmd run preview
```

開啟 Vite 顯示的本機位址，預設為 [Vue 展示](http://127.0.0.1:4173/)。開發時可用 `npm.cmd run dev`，預設埠為 5173。開發與建置預覽均代理 API、登入及 Django 靜態檔，瀏覽器使用同一個位址完成操作。[Vite 預覽代理](https://vite.dev/config/preview-options#preview-proxy)

1. 用 `scopeguard-demo-a` 登入。可先開啟「某電商網站開發專案」查看原始基準、三筆示範變更與零元摘要。
2. 回專案清單，選「新增專案」，將時薪設為 NT$1,500，輸入「原始訂單」和「試填基準」兩項後建立。
3. 在原始基準區編輯第一項為「訂單列表」，再刪除「試填基準」。刪除前會顯示項目名稱供確認。最後一項可以編輯，專案至少須保留一項基準。已被評估引用的基準保持唯讀。
4. 選「評估變更」，填寫「新增訂單匯出」、描述與判定理由，類型選「新增功能」，工時填 180 分鐘。儲存後在卡片按「編輯」，把工時改成 240 分鐘，費用應依原快照重算為 NT$6,000。按「接受變更」後，摘要應為 NT$6,000／240 分鐘。
5. 在同一個專案的原始基準區按「新增基準項目」，填寫標題「客服回覆說明」和選填說明。儲存後新項目會出現在清單，並可在評估表單中選取。
6. 另建一筆釐清評估，關聯剛新增的基準。從待決卡片按「刪除」並確認，該筆會永久移除。已接受或已拒絕的卡片保持唯讀。
7. 從頁首按「登出」，回到登入入口。用 `scopeguard-demo-b` 登入後，只會看到 B 自己的專案。用預設示範資料時，B 的清單為空。

## 用 Swagger 操作

打開 [本機 Swagger](http://127.0.0.1:8000/api/docs/)，用 `scopeguard-demo-a` 和帳號 A 的密碼登入。每個操作展開後可按 **Try it out**，再按 **Execute**。Swagger 會使用目前的 Session 並帶入寫入所需的 CSRF 權杖。[OpenAPI schema](http://127.0.0.1:8000/api/schema/)

1. 在 `GET /api/v1/projects/` 找到「某電商網站開發專案」，記下專案 id。以該 id 讀取其基準、變更清單與摘要。
2. 核對預設時薪為 NT$1,500。三個基準為 Email 與密碼登入、商品列表與搜尋、訂單列表。三筆變更初始為 PENDING，費用依序為 NT$0、NT$6,000、NT$4,500，摘要為零。
3. 用 `POST /api/v1/projects/` 的範例建立新專案。保留回應中的專案 id 和基準 id，用新專案的 id 呼叫 `POST /api/v1/projects/{id}/change-requests/`。執行 Swagger 的「新增訂單匯出」範例，應得到 180 分鐘、NT$4,500 和狀態 PENDING。
4. 把變更 id 填入 `POST /api/v1/change-requests/{id}/decision/`，選 ACCEPTED。讀取新專案的 `GET /api/v1/projects/{id}/summary/`，應為 NT$4,500、180 分鐘。再次提交決策會回 409。
5. 用另一個瀏覽器工作階段登入 `scopeguard-demo-b`。帳號 B 的清單看不到帳號 A 的專案。使用 A 的新專案 id 嘗試讀取專案或新增變更，再用 A 的 Excel 變更 id 嘗試讀變更或提交決策，四個操作皆回 404。

在 `backend/` 可另執行 `& $py manage.py spectacular --validate --fail-on-warn --file schema.yml` 匯出及驗證 OpenAPI。執行結果與背景見 [驗收紀錄](docs/ACCEPTANCE.md)、[資安設計](docs/SECURITY.md)、[產品提案](docs/PRODUCT_PROPOSAL.md) 及 [AI 協作紀錄](docs/AI_LOG.md)。

## 架構與取捨

- Vue 以 Vite 提供清單、基準維護、評估維護、決策與登出。畫面使用後端回傳的報價及摘要，並在寫入後重讀資料。同源代理保留 Django 的 Session 與 CSRF 檢查。
- Django、Django REST Framework 與 drf-spectacular 在同一個後端提供 Session 登入、登出、API 與 OpenAPI。Django ORM 將專案、基準和變更保存於 SQLite。交易確保建立專案與基準時一併保存，並保護已引用的基準及專案的最後一項基準。
- 人員負責判斷需求語意。服務驗證變更類型、基準關聯及工時。時薪為新台幣整元，報價使用 Decimal，逐筆四捨五入至整元，並保存費率快照。專案摘要直接加總已接受的追加項。日後調整專案費率時仍可重現原報價。
- 讀寫都限定為登入者的專案資料。只有待決評估能編修或刪除，決策以資料庫條件更新同時保存終態與時間。登出會結束目前的 Session，Vue 隨即清除舊資料並回到登入提示。
- SQLite 便於本機驗收，免裝獨立資料庫伺服器。決策採可攜的 ORM 條件更新，讓併發請求由同一條資料庫條件判定。MySQL 環境尚未實測。

## 使用界線

這是綁定回圈位址的本機展示。Django 開發伺服器、除錯模式與 HTTP Session 設定適用於本機試跑。Vue 和 Swagger 均可操作。接受與拒絕代表專案管理者的內部決策，費用供協商參考。
