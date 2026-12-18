# 可行性與限制分析 — 問題

上游依據：`aidlc/spaces/default/intents/261217-rag-chatbot-web/ideation/intent-capture/intent-statement.md`

---

## Q1. [架構師] 這個網頁需要和哪些既有系統整合？

意圖聲明裡這是一個全新的面試作品，資料庫放在本地。

A. 沒有，這是全新獨立的專案（只串接外部 AI 服務）
B. 需要串接學校／公司既有的帳號系統
C. 需要串接既有的資料庫或文件系統
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：意圖聲明說明是全新的面試作品，登入只用單一預建帳號，資料庫放本地）

## Q2. [架構師] 你打算串接哪個外部 AI 服務？手上有它的 API 金鑰嗎？

資料庫找不到答案時要改用外部 AI；沒有金鑰的話，這部分今天無法實際運作。

A. OpenAI（ChatGPT），已經有 API 金鑰
B. 其他服務（例如 Google Gemini、Anthropic Claude），已經有 API 金鑰
C. 還沒有任何 API 金鑰
D. 尚未定義
X. Other (please specify)

[Answer]: A

## Q3. [架構師] 網頁上傳的文件要支援哪些格式？

意圖聲明確定文件是在網頁上上傳；格式會影響今天能否完成。

A. PDF、純文字（.txt）、Markdown（.md）
B. PDF、Word（.docx）、純文字、Markdown
C. 只有純文字與 Markdown
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：期限是今天，PDF 與純文字最常見、解析最穩定；Word 可之後再加）

## Q4. [開發者] 你希望用哪種程式語言／框架來做？

這會決定之後產生的程式碼，也關係到你在面試時能不能說明自己的作品。

A. Python（例如 FastAPI 後端 + 簡單網頁前端）
B. JavaScript / TypeScript（例如 Node.js、Next.js）
C. 沒有偏好，由 AI 推薦
D. 尚未定義
X. Other (please specify)

[Answer]: C

## Q5. [平台工程師] 這個網頁要在哪裡執行？

你說資料庫放在本地就行。

A. 只在本機執行（demo 時用自己的電腦）
B. 部署到雲端（例如 AWS）讓別人連線
C. 兩者都要
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：初始需求說資料庫放本地即可，使用者只有你自己，demo 用本機執行最省時）

## Q6. [法遵] 有沒有需要遵守的法規要求？

勞基法與心臟病屬於法律與醫療內容，意圖階段已決定 AI 回復要加上提醒。

A. 沒有正式法規要求，只需在 AI 回復加上「僅供參考，非法律／醫療建議」
B. 需要符合個資或醫療資料相關法規
C. 需要符合學校／公司的資安規範
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：這是單人使用的面試作品，文件屬一般資料，提醒已在意圖階段確認）

## Q7. [專案負責人] 外部 AI 服務會依用量收費，預算可以接受多少？

A. 可以接受少量費用（例如幾美元以內）
B. 希望完全免費（改用免費額度或本機模型）
C. 預算不是問題
D. 尚未定義
X. Other (please specify)

[Answer]: A

## Q8. [專案負責人] 有沒有會卡住進度的組織因素？

A. 沒有，我自己可以決定並執行
B. 需要等別人核准或提供資源
C. 同時有其他優先的工作
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：意圖階段確認由你自己決定功能與優先順序，開發過程不需回報）

---

## Consolidated Summary Confirmation

- 既有系統整合（Q1，推薦）：沒有，全新獨立專案，只串接外部 AI
- 外部 AI（Q2）：OpenAI（ChatGPT），已有 API 金鑰
- 上傳格式（Q3，推薦）：PDF、純文字、Markdown
- 技術棧（Q4）：沒有偏好，由 AI 推薦
- 執行環境（Q5，推薦）：只在本機執行
- 法規（Q6，推薦）：沒有正式法規要求，AI 回復加「僅供參考，非法律／醫療建議」
- 預算（Q7）：可接受少量 API 費用（幾美元以內）
- 組織阻礙（Q8，推薦）：沒有

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
