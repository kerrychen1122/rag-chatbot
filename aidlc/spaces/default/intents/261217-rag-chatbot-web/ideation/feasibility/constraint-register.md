# 限制清單 — RAG 與 Chatbot 網頁

上游依據：`ideation/intent-capture/intent-statement.md`（intent-statement）

## 技術限制

| ID | 限制 | 來源 |
|----|------|------|
| C-T1 | 資料庫放在本地；共有三個：楓之谷遊戲文件、勞基法文件、心臟病相關文件 | intent-statement |
| C-T2 | 只在本機執行，不部署到雲端 | Q5 |
| C-T3 | 外部 AI 使用 OpenAI（ChatGPT），使用你已有的 API 金鑰 | Q2 |
| C-T4 | 上傳格式支援 PDF、純文字（.txt）、Markdown（.md） | Q3 |
| C-T5 | 改用外部 AI 時，可以送出問題和找到的文件片段 | intent-statement（Q12） |
| C-T6 | 不需要整合任何既有系統 | Q1 |
| C-T7 | API 金鑰不可寫死在程式碼中，要從環境變數或設定檔讀取 | 建構期規則（construction phase：Security） |
| C-T8 | 技術選型由 AI 在設計階段推薦，你沒有指定偏好 | Q4 |

## 組織限制

| ID | 限制 | 來源 |
|----|------|------|
| C-O1 | 期限是今天 | intent-statement（Q16） |
| C-O2 | 由你自己決定功能與優先順序，沒有其他核准流程 | intent-statement（Q6）；Q8 |
| C-O3 | 外部 AI 預算為少量費用（幾美元以內） | Q7 |
| C-O4 | 完成後需要 demo 展示，並交付原始碼與說明文件 | intent-statement（Q14） |

## 法規與內容限制

| ID | 限制 | 來源 |
|----|------|------|
| C-R1 | 沒有正式法規要求 | Q6 |
| C-R2 | 標註「此為 AI 回復」的回答要加上「僅供參考，非法律／醫療建議」 | intent-statement（Q13）；Q6 |
| C-R3 | 登入只有一個預先建立好的帳號 | intent-statement（Q10） |
