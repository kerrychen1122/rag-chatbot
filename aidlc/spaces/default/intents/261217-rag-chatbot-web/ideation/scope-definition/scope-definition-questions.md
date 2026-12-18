# 範圍定義 — 問題

上游依據：`ideation/intent-capture/intent-statement.md`、`ideation/feasibility/feasibility-assessment.md`、`ideation/feasibility/constraint-register.md`

---

## Q1. [產品負責人] 能交出價值的最小範圍是什麼？

期限是今天，第一版要能 demo。

A. 主流程：上傳文件到三個資料庫 → 勾選資料庫 → 問答（附出處）→ 找不到時改用 AI 並標註 → 單一帳號登入
B. 只做問答，不做上傳（文件先手動放好）
C. 主流程加上對話紀錄保存
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：意圖聲明的四項核心功能與已確認的上傳方式都在主流程內；Q8 只排除權限分級）

## Q2. [產品負責人] 哪些能力是必要（Must），哪些是加分（Could）？

A. Must：主流程全部；Could：介面美化、相關度門檻可在畫面上調整、上傳進度顯示
B. Must：只有問答與 AI 備援；其餘都是 Could
C. 全部都是 Must
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：主流程就是成功指標要驗證的內容；其他項目不影響 demo 能否成立）

## Q3. [專案負責人] 能力之間的相依關係如何處理？

A. 依相依順序：先有資料庫與上傳，才能檢索問答；AI 備援依賴檢索結果；登入獨立，可最後加上
B. 全部同時開發
C. 先做登入，再做其他
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：問答必須先有文件，AI 備援取決於檢索是否找到內容；登入與其他功能沒有相依）

## Q4. [專案負責人] 開發順序要以什麼為優先？

A. 價值優先：先讓「上傳 → 問答 → 出處」能 demo，再補 AI 備援、登入
B. 風險優先：先處理最難的「找不到答案」判斷
C. 相依優先：完全照技術相依順序
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：期限是今天，越早有可 demo 的版本，風險越低；可行性評估也建議先確保主流程）

## Q5. [專案負責人] 有沒有綁定特定能力的硬性期限？

A. 全部主流程都要在今天完成，沒有個別能力的不同期限
B. 部分能力可以晚於今天
C. 沒有硬性期限
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：意圖聲明的期限是今天，且未區分個別能力）

---

## Consolidated Summary Confirmation

- 最小範圍（Q1，推薦）：上傳文件到三個資料庫 → 勾選資料庫 → 問答附出處 → 找不到時改用 AI 並標註 → 單一帳號登入
- 必要／加分（Q2，推薦）：主流程全部為 Must；介面美化、門檻可在畫面調整、上傳進度顯示為 Could
- 相依關係（Q3，推薦）：先有資料庫與上傳才能問答；AI 備援依賴檢索結果；登入獨立
- 開發順序（Q4，推薦）：價值優先，先讓「上傳 → 問答 → 出處」能 demo，再補 AI 備援與登入
- 期限（Q5，推薦）：主流程全部今天完成

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
