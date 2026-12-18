# 領域設計 — 問題

上游依據：`inception/requirements-analysis/requirements.md`、`inception/user-stories/stories.md`、`inception/practices-discovery/team-practices.md`

---

## Q1. [架構師] 系統要拆成哪些組成部分？

A. 五個：登入（Auth）、知識庫（文件上傳、切段、索引、檢索、刪除）、問答流程（判斷門檻、組合回答與出處、決定是否改用 AI）、外部 AI 連線（OpenAI 的呼叫、逾時與錯誤）、網頁介面
B. 把文件匯入與檢索再拆成兩個部分，共六個
C. 全部做成一個部分
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：每個部分的責任與變動原因不同，但數量少，今天做得完；匯入和檢索共用同一份索引資料，分開反而要多一層協調）

## Q2. [架構師]「從資料庫找到的回答」由誰產生？（回應需求審查 R-02）

A. 有外部 AI 可用時，請 AI「只根據找到的段落」整理成回答，附出處、不加 AI 標註；外部 AI 不可用時（沒有金鑰或連線失敗），改為直接列出最相關的段落原文當作回答
B. 一律直接列出段落原文，不經 AI 整理
C. 一律請 AI 整理，AI 不可用就顯示錯誤
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：回答讀起來自然，又符合故事 AC5.1.2「沒有金鑰時資料庫問答仍可用」；回答內容受限於段落，所以仍屬「出自文件」）

## Q3. [架構師]「找相關段落」要在哪裡計算？

A. 完全在本機計算（文字轉向量與比對都在本機），不依賴外部服務
B. 使用 OpenAI 的向量服務
C. 用關鍵字比對，不用向量
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：符合「資料庫放在本地」與「沒有金鑰也能檢索」，也不增加費用）

## Q4. [架構師] 各資料由誰負責？

A. 知識庫部分負責「資料庫、文件、段落」；登入部分負責「帳號設定與登入狀態」；問答流程不保存資料（對話只在網頁上）
B. 問答流程另外保存對話紀錄
C. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：需求 FR3.5 已確定對話不保存）

---

## Consolidated Summary Confirmation

- 組成部分（Q1，推薦）：登入、知識庫、問答流程、外部 AI 連線、網頁介面，共五個
- 資料庫回答的產生方式（Q2，推薦）：外部 AI 可用時，請 AI 只依據找到的段落整理，附出處、不加 AI 標註；外部 AI 不可用時，直接列出最相關的段落原文
- 相關度計算（Q3，推薦）：完全在本機計算，不依賴外部服務
- 資料負責（Q4，推薦）：知識庫負責資料庫、文件、段落；登入負責帳號設定與登入狀態；對話不保存

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
