# 使用者故事 — 規劃與問題

上游依據：`inception/requirements-analysis/requirements.md`、`inception/practices-discovery/team-practices.md`

故事格式採 INVEST；驗收條件用 Given/When/Then；優先順序用 MoSCoW（Must / Should / Could / Won't）。

---

## Q1. [產品經理] 要寫哪些人物角色？

A. 一個主要角色「開發者本人（demo 操作者）」，加一個次要角色「面試官（看 demo、讀程式碼）」
B. 只寫開發者本人
C. 依三個資料庫的使用者分別寫三個角色（玩家、勞工、病患）
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：意圖擷取已確認使用者只有你自己，審核者是面試官；故事以操作者為主）

## Q2. [產品經理] 故事要怎麼切分？

A. 依功能區切分：登入、文件管理、問答、AI 備援，與需求的 FR1～FR4 一一對應
B. 依操作流程切分
C. 依人物角色切分
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：與需求編號一致，追溯最簡單）

## Q3. [產品經理] 故事要切多細？

A. 每個故事是使用者看得到的一個完整行為（例如「上傳文件」、「刪除文件」），約 10～15 個故事
B. 粗一點，每個功能區一個故事（約 4 個）
C. 很細，每條子需求一個故事（約 30 個）
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：每個故事可以獨立測試，數量也不會拖慢今天的進度）

---

## Consolidated Summary Confirmation

- 人物角色（Q1，推薦）：主要角色是開發者本人（demo 操作者），次要角色是面試官
- 切分方式（Q2，推薦）：依功能區切分，登入、文件管理、問答、AI 備援，對應 FR1～FR4
- 細度（Q3，推薦）：每個故事是一個使用者看得到的完整行為，約 10～15 個

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
