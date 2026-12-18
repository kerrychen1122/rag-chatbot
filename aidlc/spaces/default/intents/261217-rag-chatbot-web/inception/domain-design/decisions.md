# 架構決策紀錄

上游依據：`inception/requirements-analysis/requirements.md`（requirements）、`inception/user-stories/stories.md`（stories）、`inception/practices-discovery/team-practices.md`（team-practices）、`domain-design-questions.md`（Q1～Q4）

---

## ADR-001：拆成五個元件

- **狀態**：Accepted（2026-12-17）
- **Context**：
  - 期限是今天，需要容易測試、容易分工的結構（team-practices）。
  - 問答流程的門檻與分流規則是 demo 的核心（stories US3、US4）。
  - 外部 AI 必須能在測試中替換（team-practices Testing Posture）。
- **Decision**：拆成 Auth、KnowledgeBase、QuestionAnswering、LLMGateway、WebUI 五個元件（Q1）。
- **Consequences**：
  - 好處：商業規則集中在 QuestionAnswering，可以單獨測試；外部 AI 只有一個接觸點。
  - 代價：元件之間需要定義介面（在 Contract Design 階段處理）。
- **Alternatives Rejected**：
  - 單一元件：開發最快，但測試和替換外部 AI 都比較難，也不利於說明架構。
  - 把匯入和檢索拆開（六個元件）：兩者共用同一份索引與段落資料，拆開後資料歸屬不清楚，還要多一層同步。

## ADR-002：資料庫回答的產生方式

- **狀態**：Accepted（2026-12-17）
- **Context**：
  - 需求審查 R-02 指出沒有寫明資料庫回答由誰產生。
  - 故事 AC5.1.2 要求沒有 API 金鑰時，資料庫問答仍然可以用。
  - 故事 AC4.1.2 要求資料庫回答不加 AI 標註。
- **Decision**（Q2）：
  - 外部 AI 可用時，請它只根據檢索到的段落整理回答，附上出處，不加 AI 標註。
  - 外部 AI 不可用時，直接回傳最相關段落的原文當作回答。
- **Consequences**：
  - 好處：回答讀起來自然；沒有金鑰也能 demo 資料庫問答。
  - 代價：
    - 資料庫回答也會用到外部 AI 的額度，但因為只送少量段落，費用很低（constraint-register C-O3）。
    - 外部 AI 仍可能在段落之外補充內容。因此提示要求它只能依據段落回答，並在畫面上列出出處，讓使用者可以自行核對。
- **Alternatives Rejected**：
  - 一律直接列出原文：最可預測，但回答像搜尋結果，demo 效果較差。
  - 一律由外部 AI 整理，不可用就報錯：違反 AC5.1.2。

## ADR-003：在本機計算相關度

- **狀態**：Accepted（2026-12-17）
- **Context**：
  - 要求「資料庫放在本地就行」[desc]。
  - 沒有金鑰也要能檢索（AC5.1.2）。
  - 預算只有幾美元（constraint-register C-O3）。
- **Decision**：文字轉向量與相似度比對都在本機完成（Q3）。具體使用哪個模型和索引工具，交由後續階段選定。
- **Consequences**：
  - 好處：不依賴網路，不需要費用，資料不會外流。
  - 代價：
    - 第一次啟動需要下載本機模型，首次啟動比較慢。
    - 檢索品質取決於模型對中文的支援程度，需要選擇支援多語言的模型。
- **Alternatives Rejected**：
  - 使用 OpenAI 的向量服務：品質好，但沒有金鑰就完全不能檢索，而且每次上傳都要付費。
  - 只用關鍵字比對：最簡單，但同義詞和中英混合的問題效果很差。

## ADR-004：資料負責與對話不保存

- **狀態**：Accepted（2026-12-17）
- **Context**：
  - 每份資料都要有明確的負責元件。
  - 需求 FR3.5 規定對話不保存。
- **Decision**（Q4）：
  - KnowledgeBase 負責 KnowledgeBaseInfo、Document、Chunk。
  - Auth 負責 AccountConfig、LoginSession。
  - QuestionAnswering、LLMGateway、WebUI 都不持有永久資料。
- **Consequences**：
  - 好處：只有 KnowledgeBase 需要處理資料持久化與一致性。
  - 代價：重新整理頁面後就看不到之前的問答。這是需求本身的決定。
- **Alternatives Rejected**：由 QuestionAnswering 保存對話紀錄。這已列在需求的範圍外。

## ADR-005：元件之間一律同步呼叫

- **狀態**：Accepted（2026-12-17）
- **Context**：
  - 這是單人、本機、單一使用者的應用。
  - 上傳和問答都需要在畫面上立即得到結果（stories US2.1、US3.1）。
- **Decision**：元件之間都用同步呼叫，不使用佇列或事件。
- **Consequences**：
  - 好處：最簡單，容易除錯和測試。
  - 代價：大檔案上傳時，請求必須等到索引完成。最大檔案是 20 MB，可以接受。
- **Alternatives Rejected**：用背景工作處理匯入。可以改善大檔案的等待時間，但需要另外顯示進度與狀態查詢，超出今天的範圍。
