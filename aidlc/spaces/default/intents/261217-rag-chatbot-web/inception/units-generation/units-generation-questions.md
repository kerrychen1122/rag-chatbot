# 工作單元劃分 — 問題

上游依據：`inception/domain-design/components.md`、`inception/domain-design/decisions.md`、`inception/requirements-analysis/requirements.md`、`inception/user-stories/stories.md`、`inception/refined-mockups/mockups.md`、`inception/refined-mockups/interaction-spec.md`、team-practices（Walking Skeleton）

---

## Q1. [架構師] 工作單元依什麼來切？

A. 依功能縱切：第一個單元是端對端的細流程（上傳 → 勾選 → 提問 → 附出處的回答），其餘功能（文件管理、AI 回答、登入、打包說明）各自一個單元
B. 依元件橫切：每個元件一個單元（Auth、KnowledgeBase、QuestionAnswering、LLMGateway、WebUI）
C. 全部一個單元
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：團隊規則要求先做通一條細流程；橫切的話，要等到所有單元都完成才能跑通第一個端對端流程）

## Q2. [架構師] 單元粒度？

A. 五個單元：U1 細流程、U2 文件管理、U3 AI 回答與備援、U4 登入、U5 啟動與說明文件
B. 三個單元（把 U2、U3、U4 合併）
C. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：每個單元都能在一兩個小時內完成並單獨測試，符合今天的期限）

## Q3. [架構師] 單元之間能否並行？

A. U1 完成後，U2、U3、U4 彼此沒有相依，可以任意順序或同時做；U5 依賴其他全部單元
B. 嚴格依序一個接一個
C. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：只描述相依關係；實際順序由交付規劃階段決定）

## Q4. [架構師] 單元之間怎麼整合？

A. 同一個程式中的函式呼叫；資料只由 U1 建立的知識庫儲存負責，其他單元透過它的介面存取
B. 各單元分別提供網路 API 互相呼叫
C. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：符合 ADR-005 同步呼叫，單一使用者本機應用不需要網路分層）

## Q5. [架構師] 部署方式？

A. 單一本機服務：全部單元組成同一個程式，一個指令啟動（NFR7）
B. 每個單元各自啟動
C. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：team-practices 規定本機一個指令啟動，不部署到雲端）

---

## Consolidated Summary Confirmation

- 切法（Q1，推薦）：依功能縱切，第一個單元就是端對端細流程
- 五個單元（Q2，推薦）：
  - U1 `u1-rag-skeleton`（service）：上傳一份文件、勾選資料庫、提問、得到附出處的回答（沒有 AI 時直接列出段落原文）
  - U2 `u2-document-management`（service）：拒絕無效檔案、同名更新、文件清單、刪除與確認對話框
  - U3 `u3-ai-answering`（service）：外部 AI 連線、依段落整理回答、AI 備援與標註、AI 失敗提示、空資料庫提示
  - U4 `u4-auth`（service）：登入頁、登入保護、登出
  - U5 `u5-packaging`（packaging）：一個指令啟動、README、環境變數範例
- 相依（Q3，推薦）：U2、U3、U4 都只依賴 U1，彼此可並行；U5 依賴其他全部
- 整合（Q4，推薦）：同一個程式中的函式呼叫，資料由 U1 的知識庫儲存負責
- 部署（Q5，推薦）：單一本機服務，一個指令啟動

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
