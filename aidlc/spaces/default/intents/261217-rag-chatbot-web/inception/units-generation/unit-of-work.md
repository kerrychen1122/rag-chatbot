# 工作單元定義

上游依據：`inception/domain-design/components.md`（components）、`inception/domain-design/decisions.md`（decisions）、`inception/requirements-analysis/requirements.md`（requirements）、`inception/user-stories/stories.md`（stories）、`inception/refined-mockups/mockups.md`（mockups）、`inception/refined-mockups/interaction-spec.md`（interaction-spec）、`units-generation-questions.md`（Q1～Q5）

## 單元總表

| Unit ID | Directory | Kind | 複雜度 | 部署方式 | 涉及元件 |
|---|---|---|---|---|---|
| U1 | u1-rag-skeleton | service | L | 單一本機服務中的模組（shared） | KnowledgeBase、QuestionAnswering（kb 路徑）、WebUI（主頁面） |
| U2 | u2-document-management | service | M | 同上 | KnowledgeBase、WebUI |
| U3 | u3-ai-answering | service | M | 同上 | LLMGateway、QuestionAnswering、WebUI |
| U4 | u4-auth | service | S | 同上 | Auth、WebUI |
| U5 | u5-packaging | packaging | S | 啟動指令與說明文件 | 全部 |

所有單元組成同一個本機程式，一個指令啟動（Q5、NFR7）。這次工作只有一個儲存庫（專案根目錄），所以不另列 repos。

---

## U1 `u1-rag-skeleton` — 端對端細流程（walking skeleton）

- **說明**：最小但真的能跑的完整流程：上傳一份文件 → 勾選資料庫 → 提問 → 得到附出處的回答（team-practices Walking Skeleton）。
- **負責**：
  - 服務骨架與一個指令啟動的雛形，供後續單元擴充。
  - 三個固定資料庫（KnowledgeBaseInfo）。
  - 上傳合法檔案（.pdf、.txt、.md）、擷取文字、切段、本機向量化、建立索引、永久保存（Document、Chunk）。
  - 依勾選的資料庫檢索，套用可設定的相關度門檻（初始值寫在設定中）。
  - 達到門檻時，直接列出最相關段落的原文當作回答，附出處：檔名、資料庫、PDF 頁碼、可展開的原文（ADR-002 中「外部 AI 不可用」的路徑）。
  - 沒有段落達到門檻時，先回傳「找不到相關內容」的系統提示；U3 會把這裡換成 AI 備援。
  - 提問驗證：問題不可空白，至少勾選一個資料庫（US3.4）。
  - 主頁面：雙欄版面與窄螢幕單欄版面、DatabaseSelector、UploadPanel（上傳中與成功狀態）、ChatPanel、AnswerCard 的 kb 樣式。
- **邊界**：不包括登入、文件清單與刪除、AI 相關功能。
- **實作備註**：
  - 這個單元必須能獨立啟動並跑通端對端流程，作為後續單元的基底。
  - 向量模型與索引工具在後續設計階段選定（ADR-003）。

## U2 `u2-document-management` — 文件管理

- **說明**：完整的文件生命週期與錯誤處理。
- **負責**：
  - 拒絕不支援的格式、超過 20 MB 的檔案、完全沒有文字的 PDF；部分頁面沒有文字時回報頁碼（US2.2）。
  - 前端與伺服器端都要驗證，以伺服器端為準。
  - 同一資料庫同檔名視為更新：以原子方式取代舊版；新版被拒絕時保留舊版（US2.3）。
  - 依資料庫分組的 DocumentList，含各資料庫的文件數量（US2.4）。
  - 刪除文件與 ConfirmDialog（焦點預設在「取消」、Esc 可關閉），同步移除段落與索引（US2.5）。
  - 上傳失敗、刪除失敗、清單載入失敗的畫面提示（refined-mockups 審查 R-01）。
- **邊界**：只擴充 U1 的 KnowledgeBase 與 WebUI，不碰問答流程。

## U3 `u3-ai-answering` — AI 回答與備援

- **說明**：接上外部 AI。
- **負責**：
  - LLMGateway：金鑰只從環境變數讀取；沒有金鑰時回報「不可用」，服務仍能啟動；30 秒逾時；錯誤分類並記錄，不記錄金鑰（NFR2、NFR8）。
  - 資料庫回答：外部 AI 可用時，請它只依段落、用提問的語言整理回答，附出處，不加 AI 標註（ADR-002）。
    - 這條路徑上外部 AI 失敗（含逾時）時，退回 U1 的段落原文回答（domain-design 審查 R-02）。
  - AI 備援：取代 U1 的「找不到相關內容」提示。只送出問題和低於門檻但最相近的段落；回覆加上 ⚠ 圖示、「此為 AI 回復」、「僅供參考，非法律／醫療建議」（US4.1）。
  - AI 備援失敗時，顯示 AnswerCard 的 error 樣式和易懂的訊息（US4.2）。
  - 空資料庫提示：回答結果帶上「未納入查詢的空資料庫」清單，由畫面以 notice 樣式顯示（US3.3；domain-design 審查 R-01）。
  - AnswerCard 的 ai、notice、error 樣式。
- **邊界**：測試時以假的 LLMGateway 取代，不呼叫真的 API。

## U4 `u4-auth` — 登入

- **說明**：單一預建帳號的登入保護。
- **負責**：
  - 登入頁（LoginForm）：空白欄位與帳密錯誤的狀態；登入成功後游標移到提問框（US1.1）。
  - 帳密只從環境變數或不納入版本控制的設定檔讀取（US5.2）。
  - 伺服器端對每個受保護的請求強制檢查登入，與畫面上的導向分開（domain-design 審查 R-03）。
  - 登入狀態在關閉瀏覽器後仍維持，閒置 8 小時失效（US1.2）。
  - 登出（US1.3）。
- **邊界**：不做註冊與權限等級（範圍外）。

## U5 `u5-packaging` — 啟動與交付說明

- **說明**：讓別人依 README 在本機一個指令啟動（US5.1）。
- **負責**：
  - 一個指令啟動整個服務。
  - 環境變數範例檔，內含 OpenAI 金鑰與登入帳密的欄位，但沒有任何真實值（US5.2）。
  - 確認機密檔案不會被版本控制追蹤。
  - README：安裝、設定、啟動、冒煙測試步驟、示範用的範例文件說明。
  - 本機完整檢查指令（lint、測試、覆蓋率）的說明。
- **邊界**：不做雲端部署。
