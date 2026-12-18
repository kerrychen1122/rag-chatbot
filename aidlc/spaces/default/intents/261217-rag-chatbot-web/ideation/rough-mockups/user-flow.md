# 使用流程 — RAG 與 Chatbot 網頁

上游依據：`ideation/intent-capture/intent-statement.md`（intent-statement）、`ideation/scope-definition/scope-document.md`（scope-document 的價值流）、`ideation/scope-definition/intent-backlog.md`（intent-backlog）

## 流程 1：登入（intent-backlog IB-4）

```
Flow: 登入
Persona: 開發者本人（唯一使用者）
Trigger: 開啟網頁
Steps:
  1. 登入頁 -> 輸入帳號密碼並按登入 -> 驗證預建帳號
  2. 驗證成功 -> 進入主頁面
Success outcome: 看到主頁面
Error paths:
  - 帳號或密碼錯誤 -> 顯示「帳號或密碼不正確」 -> 重新輸入（保留帳號）
  - 未登入直接開啟主頁面網址 -> 導回登入頁
```

## 流程 2：上傳文件（intent-backlog IB-1）

```
Flow: 上傳文件
Persona: 開發者本人
Trigger: 在主頁面左側選擇資料庫與檔案
Steps:
  1. 主頁面 -> 選擇「上傳到哪個資料庫」 -> 下拉選單顯示三個資料庫
  2. 主頁面 -> 選擇檔案並按上傳 -> 擷取文字並加入該資料庫
  3. 上傳完成 -> 文件出現在該資料庫的文件清單
Success outcome: 顯示「上傳成功」，文件清單更新
Error paths:
  - 格式不是 PDF、純文字、Markdown -> 顯示「不支援這個檔案格式」 -> 換檔案
  - PDF 沒有可擷取的文字（例如掃描檔） -> 顯示「這份 PDF 沒有可讀取的文字」 -> 換檔案
  - 未選擇資料庫或檔案 -> 上傳按鈕停用
```

## 流程 3：提問與回答（intent-backlog IB-2、IB-3）

```
Flow: 提問與回答
Persona: 開發者本人
Trigger: 在聊天面板輸入問題
Steps:
  1. 主頁面 -> 勾選一個或多個資料庫 -> 送出按鈕可用
  2. 主頁面 -> 輸入問題並送出 -> 只在勾選的資料庫中找相關段落
  3a. 找到相關度夠高的段落 -> 依段落產生回答 -> 顯示回答與出處文件
  3b. 找不到相關度夠高的段落 -> 改由外部 AI 回答 -> 顯示回答、「此為 AI 回復」標籤與「僅供參考，非法律／醫療建議」
Success outcome: 看到回答，以及出處或 AI 回復標註
Error paths:
  - 沒有勾選任何資料庫 -> 送出停用並提示「請至少勾選一個資料庫」
  - 勾選的資料庫裡沒有任何文件 -> 視為找不到，走 3b
  - 外部 AI 逾時或無法連線 -> 顯示「AI 服務暫時無法使用，請稍後再試」 -> 稍後重問
```

## 流程總覽

```mermaid
flowchart TD
  A["開啟網頁"] --> B{"已登入?"}
  B -- "否" --> C["登入頁"]
  C --> D{"帳號密碼正確?"}
  D -- "否" --> C
  D -- "是" --> E["主頁面"]
  B -- "是" --> E
  E --> F["上傳文件到指定資料庫"]
  E --> G["勾選資料庫並提問"]
  G --> H{"勾選的資料庫中有相關段落?"}
  H -- "有" --> I["顯示回答與出處"]
  H -- "沒有" --> J["外部 AI 回答"]
  J --> K["顯示 AI 回復標籤與僅供參考提醒"]
```

<!-- Text fallback: 開啟網頁時若未登入就到登入頁，帳號密碼正確後進入主頁面。主頁面可以上傳文件到指定資料庫，或勾選資料庫後提問。若勾選的資料庫有相關段落，顯示回答與出處；若沒有，由外部 AI 回答，並顯示 AI 回復標籤與僅供參考提醒。 -->
