# 工作單元相依關係

上游依據：`inception/domain-design/components.md`（components）、`inception/domain-design/decisions.md`（decisions）、`units-generation-questions.md`（Q3、Q4）

## 相依圖

```yaml
units:
  - name: u1-rag-skeleton
    kind: service
    depends_on: []
  - name: u2-document-management
    kind: service
    depends_on: [u1-rag-skeleton]
  - name: u3-ai-answering
    kind: service
    depends_on: [u1-rag-skeleton]
  - name: u4-auth
    kind: service
    depends_on: [u1-rag-skeleton]
  - name: u5-packaging
    kind: packaging
    depends_on: [u1-rag-skeleton, u2-document-management, u3-ai-answering, u4-auth]
```

```mermaid
graph TD
  U2[u2-document-management] --> U1[u1-rag-skeleton]
  U3[u3-ai-answering] --> U1
  U4[u4-auth] --> U1
  U5[u5-packaging] --> U1
  U5 --> U2
  U5 --> U3
  U5 --> U4
```

<!-- Text fallback: U2、U3、U4 各自依賴 U1；U5 依賴 U1、U2、U3、U4。箭頭表示「依賴」。 -->

這張圖沒有循環。

## 為什麼有這些相依

| 單元 | 依賴 | 原因 |
|---|---|---|
| U2 | U1 | 擴充 U1 建立的知識庫儲存、上傳流程與主頁面 |
| U3 | U1 | 替換 U1 的「找不到相關內容」路徑，並沿用它的檢索與出處 |
| U4 | U1 | 保護 U1 建立的服務入口與主頁面 |
| U5 | U1～U4 | 說明文件與啟動指令要涵蓋所有功能和所有環境變數 |

## 整合點

| 整合點 | 提供者 | 使用者 | 方式 |
|---|---|---|---|
| 知識庫介面（上傳、檢索、列出、刪除） | U1（U2 擴充） | U2、U3 | 同一程式內的同步函式呼叫（ADR-005） |
| 問答結果結構（回答類型、內容、出處、系統提示） | U1（U3 擴充） | U3、畫面 | 同上 |
| 服務入口與主頁面 | U1 | U2、U3、U4 | 同上 |
| 登入檢查 | U4 | 服務入口 | 同上 |
| 環境變數清單 | U3、U4 | U5 | 設定檔 |

具體的資料形狀在 Contract Design 階段定義。

## 可並行的部分

- U1 完成後，U2、U3、U4 之間沒有相依，可以用任何順序開發，也可以同時開發。每個單元只需要 U1 和專案當時的狀態就能通過自己的測試。
- U5 要等其他四個單元都完成。
- 實際的開發順序由交付規劃階段決定。

## 細流程（walking skeleton）

U1 是相依圖中第一個、也是唯一沒有相依的單元，它本身就是端對端的細流程：上傳 → 勾選 → 提問 → 附出處的回答。它不需要外部 AI、不需要登入，自己就能啟動並跑通，所以可以在其他單元開始之前，用你同意的驗證指令證明整條流程接得起來。
