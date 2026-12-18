# 開發做法確認 — 問題

這是新專案，還沒有既有程式碼或版本控制；以下建議答案取自框架預設（`aidlc/spaces/default/memory/org.md`），並依「今天完成、單人開發、只在本機執行」調整。

---

## Q1. [發佈工程師] 程式碼要怎麼管理、合併到哪裡？

A. 用 git 管理，只用一個主分支 `main`，單人開發直接提交到 `main`，不走 pull request
B. 用 git，每個功能開分支，透過 pull request 合併到 `main`
C. 不使用版本控制
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：單人、期限今天，pull request 沒有審核者，只會增加步驟；交付原始碼仍需要版本紀錄）

## Q2. [發佈工程師] 要不要先做一條從頭到尾都能跑的最小版本？（「走路骨架」是指先做一個最陽春、但整條流程都能跑通的版本，證明各部分接得起來，再補上真正的功能。）

A. 要：先讓「上傳一份文件 → 勾選資料庫 → 提問 → 得到附出處的回答」最簡單地跑通，再補其他功能
B. 不要，直接逐一完成各功能
C. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：與範圍定義選的「價值優先」一致，越早有可 demo 的版本，今天交不出東西的風險越低）

## Q3. [品質工程師] 測試要怎麼做？

A. 先寫功能、再補該層的測試（test-after）；使用該語言常見的測試工具在本機執行；以框架預設的 80% 行覆蓋率為目標
B. 先寫測試再寫功能（TDD）
C. 只做手動測試
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：框架預設做法；期限緊，test-after 最省時間，且自動化測試在面試時也是加分項）

## Q4. [發佈工程師] 要怎麼部署？

A. 不部署到伺服器；在本機用一個指令啟動，README 寫清楚步驟
B. 部署到雲端
C. 用 Docker 容器在本機執行
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：你已確認只在本機執行）

## Q5. [開發者] 程式碼風格怎麼定？

A. 依所選語言的慣例與常用工具（例如 Python 用 Black 和 Ruff、JavaScript 用 Prettier），命名用該語言慣用寫法
B. 自訂一套風格規範
C. 不設規範
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：框架預設；技術選型還沒定，先定原則，由設計階段選定的語言決定工具）

## Q6. [資安工程師] 有沒有必須遵守或禁止的硬性規定？

A. 沒有額外的硬性規定（不把 API 金鑰寫進程式碼已是建構階段的既有規則）
B. 有，我要補充
C. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：你沒有提出任何硬性規定）

---

## Consolidated Summary Confirmation

- 程式碼管理（Q1，推薦）：用 git，只用 `main` 分支，單人直接提交，不走 pull request
- 先做最小可跑版本（Q2，推薦）：要，先讓「上傳 → 勾選 → 提問 → 附出處回答」跑通
- 測試（Q3，推薦）：先寫功能再補測試，本機執行，目標 80% 行覆蓋率
- 部署（Q4，推薦）：不部署，本機一個指令啟動，README 寫清楚
- 程式碼風格（Q5，推薦）：依所選語言慣例與常用工具
- 硬性規定（Q6，推薦）：沒有額外規定

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
