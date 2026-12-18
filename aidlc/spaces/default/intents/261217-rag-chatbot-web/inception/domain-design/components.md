# 元件目錄 — RAG 與 Chatbot 網頁

上游依據：`inception/requirements-analysis/requirements.md`（requirements）、`inception/user-stories/stories.md`（stories）、`inception/practices-discovery/team-practices.md`（team-practices）、`domain-design-questions.md`（Q1～Q4）

```yaml
components:
  - name: Auth
    summary: 單一預建帳號的登入、登出與登入狀態管理
    behaviour: >
      帳號與密碼只從環境變數或不納入版本控制的設定檔讀取，不寫在程式碼中（FR1.1、NFR2）。
      驗證帳密，錯誤時回傳通用的「帳號或密碼不正確」，不透露哪一欄錯（FR1.2）。
      登入成功後建立登入狀態；關閉瀏覽器後仍維持，閒置 8 小時失效（FR1.4、AC1.2.4）。
      登出時清除登入狀態（FR1.5）。
      對其他元件提供「目前請求是否已登入」的判斷；未登入的請求一律拒絕（NFR3）。
    responsibilities:
      - 驗證帳密
      - 建立、延長、清除登入狀態
      - 判斷請求是否已登入
    depends_on: []
    dependents:
      - component: WebUI
        interaction: 登入、登出，以及每個受保護請求的登入檢查
    external_dependencies:
      - name: 環境變數或本機設定檔
        kind: other
        purpose: 讀取預建帳號與密碼
    entities:
      - name: AccountConfig
        identifier: username
        attributes: [username, passwordSecret]
      - name: LoginSession
        identifier: sessionId
        attributes: [sessionId, username, lastActiveAt, expiresAt]

  - name: KnowledgeBase
    summary: 三個本地資料庫的文件匯入、切段、索引、檢索與刪除
    behaviour: >
      三個資料庫固定為 maplestory、labor_law、heart_disease，不可新增或刪除（FR2）。
      匯入時驗證副檔名只能是 .pdf、.txt、.md，大小不超過 20 MB；伺服器端必驗（FR2.2、FR2.3、NFR4）。
      擷取文字：PDF 完全沒有文字就拒絕；部分頁面沒有文字時接受，並回報這些頁碼（FR2.4）。
      文字切成段落，記錄每段的來源文件與頁碼（PDF 才有頁碼），在本機轉成向量並建立索引（domain-design Q3）。
      同一資料庫同檔名視為更新，以原子方式取代舊段落；新版被拒絕時，舊版保持不變（FR2.5）。
      刪除文件時同步移除它的段落與索引（FR2.7）。
      所有資料存在本機磁碟，重新啟動後仍在（FR2.9）。
      檢索只在指定的資料庫中進行，依相關度分數排序，回傳段落、分數與出處（FR3.4）。
      同時回報哪些指定的資料庫沒有文件（FR3.7）。
    responsibilities:
      - 文件匯入與驗證
      - 文字擷取與切段
      - 本機向量化與索引
      - 依指定資料庫檢索
      - 文件清單與刪除
    depends_on: []
    dependents:
      - component: WebUI
        interaction: 上傳、列出、刪除文件
      - component: QuestionAnswering
        interaction: 依勾選的資料庫檢索相關段落
    external_dependencies:
      - name: 本機向量索引與檔案儲存
        kind: database
        purpose: 永久保存文件中繼資料、段落與向量
      - name: 本機文字向量模型
        kind: other
        purpose: 在本機把文字轉成向量，不呼叫外部服務
    entities:
      - name: KnowledgeBaseInfo
        identifier: kbId
        attributes: [kbId, displayName]
      - name: Document
        identifier: documentId
        attributes: [documentId, kbId, fileName, fileType, sizeBytes, pageCount, pagesWithoutText, uploadedAt]
      - name: Chunk
        identifier: chunkId
        attributes: [chunkId, documentId, kbId, text, pageNumber, embedding]

  - name: QuestionAnswering
    summary: 一次問答的流程：檢索、門檻判斷、產生回答、決定出處或 AI 備援
    behaviour: >
      驗證問題不可空白、至少指定一個資料庫（FR3.1、NFR4）。
      只向 KnowledgeBase 檢索使用者勾選的資料庫（FR3.4）。
      最高分段落達到可設定的相關度門檻，就走「資料庫回答」（FR3.2、FR3.3）：
      外部 AI 可用時，請它只根據這些段落、用提問的語言整理回答（FR3.6）；
      外部 AI 不可用時，直接回傳最相關的段落原文（domain-design Q2）。
      兩種方式都附出處，不加 AI 標註（FR4.3）。
      沒有段落達到門檻時（包括勾選的資料庫都沒有文件），走「AI 備援」（FR4）：
      只把問題，以及勾選資料庫中低於門檻但最相近的段落（若有）送給外部 AI（FR4.5）；
      回覆標記為 AI 回復，並附免責說明（FR4.1、FR4.2）。
      AI 備援失敗（逾時、沒有金鑰、連線失敗）時，回傳統一的錯誤種類，不夾帶原始錯誤內容（FR4.4、NFR8）。
      每次問答獨立處理，不保存對話（FR3.5）。
    responsibilities:
      - 驗證提問
      - 門檻判斷與分流
      - 組合回答、出處、系統提示
      - 標記回答類型（kb、ai、error）
    depends_on:
      - component: KnowledgeBase
        interaction: 檢索勾選資料庫的相關段落
        style: sync
      - component: LLMGateway
        interaction: 依段落整理回答，或執行 AI 備援
        style: sync
    dependents:
      - component: WebUI
        interaction: 送出問題並取得回答
    external_dependencies: []
    entities: []

  - name: LLMGateway
    summary: 封裝與外部 AI（OpenAI）的唯一連線
    behaviour: >
      API 金鑰只從環境變數讀取（NFR2）；沒有金鑰時回報「不可用」，不讓服務無法啟動（AC5.1.2）。
      提供兩種呼叫：依段落整理回答（grounded），以及一般 AI 回答（fallback）。
      每次呼叫的逾時上限為 30 秒（NFR1、FR4.4）。
      把逾時、連線失敗、金鑰無效歸類成統一的錯誤種類並記錄到伺服器日誌，不記錄金鑰本身（NFR8）。
      測試時可以替換成假的實作（team-practices Testing Posture）。
    responsibilities:
      - 組合給外部 AI 的提示內容
      - 呼叫外部 AI 並處理逾時
      - 錯誤分類與記錄
    depends_on: []
    dependents:
      - component: QuestionAnswering
        interaction: 產生資料庫回答或 AI 備援回答
    external_dependencies:
      - name: OpenAI API
        kind: third-party-api
        purpose: 產生回答
    entities: []

  - name: WebUI
    summary: 瀏覽器端畫面，以及對瀏覽器提供的請求入口
    behaviour: >
      依 refined-mockups 呈現登入頁、主頁面、刪除確認對話框與各種狀態。
      除了登入以外，每個請求都先交給 Auth 檢查；未登入就導回登入頁（FR1.3）。
      顯示三種回覆卡片，AI 回復一律帶有圖示、文字標註與免責說明（FR4.1、FR4.2）。
      前端也做格式、大小、空白檢查，但以伺服器端結果為準（NFR4）。
      錯誤只顯示使用者看得懂的訊息（NFR8）；符合無障礙檢查清單（NFR6）。
      對話只存在頁面上，重新整理或登出就清空（FR3.5）。
    responsibilities:
      - 畫面呈現與互動
      - 請求入口與登入保護
      - 錯誤訊息的使用者化
    depends_on:
      - component: Auth
        interaction: 登入、登出、登入檢查
        style: sync
      - component: KnowledgeBase
        interaction: 上傳、列出、刪除文件
        style: sync
      - component: QuestionAnswering
        interaction: 提問
        style: sync
    dependents: []
    external_dependencies: []
    entities: []
```

## 元件圖

```mermaid
graph LR
  WebUI -->|"登入 / 登入檢查"| Auth
  WebUI -->|"上傳 / 列出 / 刪除"| KnowledgeBase
  WebUI -->|"提問"| QuestionAnswering
  QuestionAnswering -->|"檢索勾選的資料庫"| KnowledgeBase
  QuestionAnswering -->|"整理回答 / AI 備援"| LLMGateway
```

<!-- Text fallback: WebUI 呼叫 Auth（登入、登入檢查）、KnowledgeBase（上傳、列出、刪除）、QuestionAnswering（提問）；QuestionAnswering 呼叫 KnowledgeBase（檢索）與 LLMGateway（整理回答、AI 備援）。 -->

## 元件摘要

| Component | Purpose | Depends On | Dependents | Entities Owned |
|---|---|---|---|---|
| Auth | 單一帳號登入與登入狀態 | — | WebUI | AccountConfig、LoginSession |
| KnowledgeBase | 文件匯入、索引、檢索、刪除 | — | WebUI、QuestionAnswering | KnowledgeBaseInfo、Document、Chunk |
| QuestionAnswering | 問答流程與分流 | KnowledgeBase、LLMGateway | WebUI | — |
| LLMGateway | 外部 AI 連線 | — | QuestionAnswering | — |
| WebUI | 畫面與請求入口 | Auth、KnowledgeBase、QuestionAnswering | — | — |

## 資料負責

| Entity | Owning Component | Identifier | Attributes | References |
|---|---|---|---|---|
| AccountConfig | Auth | username | username、passwordSecret | — |
| LoginSession | Auth | sessionId | sessionId、username、lastActiveAt、expiresAt | — |
| KnowledgeBaseInfo | KnowledgeBase | kbId | kbId、displayName | — |
| Document | KnowledgeBase | documentId | documentId、kbId、fileName、fileType、sizeBytes、pageCount、pagesWithoutText、uploadedAt | — |
| Chunk | KnowledgeBase | chunkId | chunkId、documentId、kbId、text、pageNumber、embedding | — |

## 外部依賴

| Component | Dependency | Kind | Purpose |
|---|---|---|---|
| Auth | 環境變數或本機設定檔 | other | 預建帳密 |
| KnowledgeBase | 本機向量索引與檔案儲存 | database | 保存文件、段落與向量 |
| KnowledgeBase | 本機文字向量模型 | other | 在本機向量化 |
| LLMGateway | OpenAI API | third-party-api | 產生回答 |

## 拆分理由

| Component | 為何獨立 |
|---|---|
| Auth | 關注點不同（安全）；與其他功能沒有資料相依，可以最後加上（scope-definition Q3） |
| KnowledgeBase | 唯一擁有永久資料的元件；匯入與檢索共用同一份索引，所以放在一起 |
| QuestionAnswering | demo 的核心商業規則（門檻、分流、標註）集中在這裡，方便測試 |
| LLMGateway | 唯一接觸外部服務與金鑰的地方；測試時可以整個替換成假的實作 |
| WebUI | 畫面變動頻率最高，與商業規則分開 |

**被否決的拆法**：把 KnowledgeBase 拆成「匯入」和「檢索」兩個元件（ADR-001）；把全部功能放在單一元件（ADR-001）。

## Assumptions & Open Questions

- 相關度門檻的初始值、切段長度，以及具體使用的向量模型與索引，交給後續的 NFR 與設計階段決定。
