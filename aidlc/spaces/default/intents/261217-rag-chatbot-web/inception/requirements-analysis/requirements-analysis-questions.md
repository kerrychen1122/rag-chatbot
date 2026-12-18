# 需求分析 — 問題

上游依據：`ideation/intent-capture/intent-statement.md`、`ideation/scope-definition/scope-document.md`、`inception/practices-discovery/team-practices.md`

---

## Q1. [產品經理] 上傳後的文件，需要可以刪除嗎？

A. 需要：每個資料庫的文件清單可刪除單一文件（刪除後不再被檢索到）
B. 不需要，第一版只能新增
C. 需要清空整個資料庫的功能
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：demo 時上傳錯檔案可以馬上修正；成本低）

## Q2. [產品經理] 同一份文件重複上傳到同一個資料庫時怎麼辦？

A. 以檔名判斷，同名檔案視為更新：取代舊內容，不產生重複段落
B. 允許重複
C. 拒絕上傳並提示已存在
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：重複內容會讓檢索結果重複出現，取代最直覺）

## Q3. [產品經理] 單一檔案大小上限？

A. 20 MB，超過就拒絕並提示
B. 不設上限
C. 5 MB
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：一般 PDF 文件足夠，也避免處理過久）

## Q4. [產品經理] 對話紀錄要保存嗎？

A. 只在目前頁面保留，重新整理或登出就清空；每次提問獨立回答（不帶前文）
B. 存到資料庫，下次登入還看得到
C. 帶前文的多輪對話
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：範圍文件沒有列對話紀錄；每題獨立回答也讓「出處」與「AI 回復」的判斷更清楚）

## Q5. [產品經理] 回答要等多久才算可以接受？

A. 從資料庫找到答案：10 秒內顯示；改用外部 AI：30 秒內顯示，超過 30 秒視為逾時並顯示錯誤
B. 不設要求
C. 全部 3 秒內
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：單人本機 demo，產生回答本身就需要數秒；30 秒逾時與可行性評估 R5 的因應一致）

## Q6. [產品經理] 登入狀態要維持多久？

A. 關閉瀏覽器或登出前都維持登入；閒置 8 小時自動失效
B. 每次開網頁都要重新登入
C. 永久登入
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：demo 過程不會突然被登出，也不會永久有效）

## Q7. [產品經理] 帳號密碼要放在哪裡？

A. 帳號與密碼從設定檔或環境變數讀取（密碼不寫在程式碼中），README 說明預設帳號怎麼設定
B. 寫死在程式碼中
C. 存在資料庫並提供修改密碼畫面
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：與「不把機密寫進程式碼」的規則一致，也方便面試官自行設定）

## Q8. [產品經理] 回答使用什麼語言？

A. 以使用者提問的語言回答（中文提問就用繁體中文回答）
B. 一律繁體中文
C. 一律英文
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：楓之谷或醫學文件可能是英文，但回答跟著提問語言最自然）

---

## Consolidated Summary Confirmation

- 刪除文件（Q1，推薦）：可以刪除單一文件，刪除後不再被檢索
- 重複上傳（Q2，推薦）：同一資料庫同檔名視為更新，取代舊內容
- 檔案大小（Q3，推薦）：上限 20 MB
- 對話紀錄（Q4，推薦）：只在目前頁面保留，每題獨立回答
- 回應時間（Q5，推薦）：資料庫回答 10 秒內；AI 回答 30 秒內，超過顯示逾時錯誤
- 登入維持（Q6，推薦）：登出前維持，閒置 8 小時失效
- 帳密存放（Q7，推薦）：從設定檔或環境變數讀取，不寫在程式碼
- 回答語言（Q8，推薦）：跟提問語言相同

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
