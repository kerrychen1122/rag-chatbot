# 需求文件 — RAG 與 Chatbot 網頁

## Sources

- [desc] Initial description: 我要做一個RAG和chatbot的網頁，資料庫放在本地就行，主要功能有 1.要有3個資料庫第一個資料庫放楓之谷遊戲文件第二個資料庫放勞基法文件第三個資料庫放心臟病相關文件 2.要可以勾選某一個或多個資料庫 3. chatbot要根據我勾選的資料庫去回答我的問題，如果找不到答案在幫我用串接chatgpt或其他的來AI回答(下面要註記此為AI回復) 4. 要有登入功能
- [scope] Workflow-selected scope: `mvp`
- 上游文件：`ideation/intent-capture/intent-statement.md`（intent-statement）、`ideation/scope-definition/scope-document.md`（scope-document）、`inception/practices-discovery/team-practices.md`（team-practices）、`ideation/feasibility/constraint-register.md`、`ideation/rough-mockups/wireframes.md`
- [Q1]–[Q8]：`requirements-analysis-questions.md` 的答案（摘要已確認）

## 意圖分析

開發者要在今天完成一個可以在本機 demo 的面試作品，展示「檢索增強生成（RAG）」：問題只從使用者勾選的知識庫中找答案並標明出處，找不到時才改由外部 AI 回答，並清楚標註那是 AI 回復 [desc]（intent-statement）。重點是**答案可信度可辨識**（出處或 AI 標註）以及**可以順利 demo**（scope-document）。

- 類型：新功能（greenfield）；範圍：單一網頁應用；複雜度：中等。

## 功能需求

### 登入（FR1）

- **FR1** 系統只允許一個預先建立的帳號登入；未登入時只能看到登入頁 [desc]（intent-statement）。
  - **FR1.1** 帳號與密碼從設定檔或環境變數讀取，不寫在程式碼中 [Q7]。
  - **FR1.2** 帳號或密碼錯誤時顯示「帳號或密碼不正確」，並保留已輸入的帳號（wireframes）。
  - **FR1.3** 未登入直接開啟主頁面時，導回登入頁（user-flow）。
  - **FR1.4** 登入狀態維持到登出；閒置 8 小時後失效，需要重新登入 [Q6]。
  - **FR1.5** 主頁面提供登出按鈕（IB-4 的附帶功能，wireframes）。

驗收：
- Given 正確帳密，When 送出登入，Then 進入主頁面。
- Given 錯誤密碼，When 送出登入，Then 顯示錯誤訊息且仍在登入頁。
- Given 未登入，When 直接開啟主頁面網址或呼叫問答功能，Then 被拒絕或導回登入頁。

### 資料庫與文件上傳（FR2）

- **FR2** 系統有三個固定的本地資料庫：楓之谷遊戲文件、勞基法文件、心臟病相關文件 [desc]。
  - **FR2.1** 使用者可選擇目標資料庫並上傳文件；支援 PDF、.txt、.md（constraint-register C-T4）。
  - **FR2.2** 不支援的格式要拒絕並顯示「不支援這個檔案格式」。
  - **FR2.3** 單一檔案上限 20 MB，超過就拒絕並提示 [Q3]。
  - **FR2.4** PDF 完全沒有可擷取的文字（例如掃描檔）時，拒絕並顯示「這份 PDF 沒有可讀取的文字」；只有部分頁面沒有文字時，仍接受上傳，並提示哪幾頁沒有文字（wireframes 審查 R-01）。
  - **FR2.5** 同一資料庫上傳同名檔案視為更新：取代舊內容，不產生重複段落 [Q2]。
  - **FR2.6** 每個資料庫顯示已上傳的文件清單。
  - **FR2.7** 可刪除單一文件；刪除後該文件內容不再被檢索到 [Q1]。
  - **FR2.8** 上傳中顯示「上傳中…」並停用上傳按鈕；成功顯示「上傳成功」並更新文件清單（wireframes 審查 R-02）。
  - **FR2.9** 上傳的文件在重新啟動服務後仍然存在（資料庫放在本地，[desc]）。

驗收：
- Given 一份含文字的 PDF，When 上傳到「勞基法」，Then 文件出現在勞基法清單，且之後可被檢索。
- Given 一份 .docx 或 25 MB 的檔案，When 上傳，Then 被拒絕並顯示對應訊息。
- Given 已上傳 a.pdf，When 再次上傳 a.pdf 到同一資料庫，Then 清單只有一份 a.pdf，檢索不會出現重複段落。

### 勾選資料庫與問答（FR3）

- **FR3** 使用者可勾選一個或多個資料庫後提問；系統只從勾選的資料庫檢索 [desc]。
  - **FR3.1** 沒有勾選任何資料庫時，送出按鈕停用並提示「請至少勾選一個資料庫」（wireframes）。
  - **FR3.2** 檢索結果的相關度達到門檻時，依找到的段落產生回答，並列出出處文件名稱（intent-statement）。
  - **FR3.3** 相關度門檻可以設定（不寫死），初始值在設計階段決定（intent-statement Q9；feasibility R2）。
  - **FR3.4** 未勾選的資料庫內容絕不出現在回答或出處中 [desc]。
  - **FR3.5** 每次提問獨立回答，不帶入前面的對話；對話只保留在目前頁面，重新整理或登出就清空 [Q4]。
  - **FR3.6** 以提問的語言回答 [Q8]。
  - **FR3.7** 勾選的資料庫中有一個沒有文件時，仍查詢其他勾選的資料庫，並提示「某資料庫沒有文件，未納入查詢」（wireframes 審查 R-01）。

驗收：
- Given 「楓之谷」有相關文件且只勾選楓之谷，When 問楓之谷相關問題，Then 回答附上楓之谷文件的出處。
- Given 只勾選「勞基法」，When 問一個只有「心臟病」資料庫才有答案的問題，Then 回答不得引用心臟病文件。

### 找不到答案時的 AI 備援（FR4）

- **FR4** 勾選的資料庫中沒有達到門檻的段落（包含勾選的資料庫都沒有文件）時，改由外部 AI（OpenAI）回答 [desc]（constraint-register C-T3）。
  - **FR4.1** AI 回答下方標註「此為 AI 回復」，標註同時使用圖示與文字，不只靠顏色 [desc]（rough-mockups Q6）。
  - **FR4.2** AI 回答下方另外附上「僅供參考，非法律／醫療建議」（intent-statement Q13）。
  - **FR4.3** 從資料庫找到的回答不加這兩個標註（intent-statement Q13）。
  - **FR4.4** 外部 AI 逾時（30 秒）或無法連線時，顯示「AI 服務暫時無法使用，請稍後再試」，不讓畫面卡住 [Q5]。
  - **FR4.5** 送給外部 AI 的內容可以包含問題和找到的段落（intent-statement Q12）。

驗收：
- Given 勾選的資料庫沒有相關內容，When 提問，Then 顯示 AI 回答，下方有「此為 AI 回復」與「僅供參考，非法律／醫療建議」。
- Given 外部 AI 無法連線，When 觸發備援，Then 顯示錯誤訊息，且可以再次提問。

## 非功能需求

- **NFR1 回應時間**：在 demo 用的電腦上，從資料庫找到答案時 10 秒內顯示；改用外部 AI 時 30 秒內顯示，超過即逾時 [Q5]。
- **NFR2 安全**：OpenAI API 金鑰與登入密碼只從環境變數或不納入版本控制的設定檔讀取，不出現在程式碼或 git 紀錄中（team-practices Deployment；constraint-register C-T7）。
- **NFR3 安全**：除登入頁外，所有頁面與功能都需要已登入；未登入的請求被拒絕（FR1）。
- **NFR4 輸入驗證**：上傳檔案的格式與大小、提問內容（不可空白）在伺服器端驗證（construction 護欄）。
- **NFR5 可測試性**：自動化測試達 80% 行覆蓋率；測試中的 OpenAI 呼叫以 mock 取代，不需要真的金鑰（team-practices Testing Posture）。
- **NFR6 無障礙**：所有功能可用鍵盤操作，表單有可見標籤，新回覆以螢幕報讀可宣告的方式呈現，AI 標註不只靠顏色（rough-mockups Q6）。
- **NFR7 可執行性**：依 README，在本機用一個指令啟動整個服務（team-practices Deployment）。
- **NFR8 錯誤處理**：所有錯誤以使用者看得懂的訊息呈現，不顯示原始錯誤碼或堆疊追蹤；伺服器端記錄錯誤（construction 護欄）。

## 限制

- 只在本機執行，不部署到雲端（constraint-register C-T2）。
- 外部 AI 使用 OpenAI 與使用者既有的 API 金鑰（C-T3）；預算為幾美元以內（C-O3）。
- 期限是今天（C-O1）。
- 技術選型由設計階段推薦（C-T8）。

## 假設

- 三個資料庫的文件量屬於單人 demo 規模（每個資料庫數十份文件以內），本機效能足夠（feasibility A1）。
- demo 用的電腦可以連上網路，供外部 AI 使用（feasibility A3）。

## 範圍外

- 使用者權限分級、註冊、第三方登入、修改密碼畫面（scope-document；[Q7]）。
- 雲端部署（scope-document）。
- .docx 等其他上傳格式（scope-document）。
- 對話紀錄永久保存、多輪上下文對話 [Q4]。
- 加分項（介面美化、畫面上調整門檻、上傳進度條）不列為必要需求（scope-document）。

## Assumptions & Open Questions

- 開放問題：相關度門檻初始值與「出處」顯示到檔名或頁碼，留到設計階段決定（FR3.3）。
- 開放問題：專案尚未 `git init`；建構前需完成（team-practices Way of Working）。
