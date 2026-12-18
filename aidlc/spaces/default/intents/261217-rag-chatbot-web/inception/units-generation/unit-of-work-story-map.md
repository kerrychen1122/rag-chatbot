# 故事與工作單元對應

上游依據：`inception/user-stories/stories.md`（stories）、`inception/refined-mockups/mockups.md`（mockups）、`inception/refined-mockups/interaction-spec.md`（interaction-spec）、`unit-of-work.md`

## 對應表

| Story | Unit ID | Directory | Reached through |
|---|---|---|---|
| US1.1 | U4 | u4-auth | — |
| US1.2 | U4 | u4-auth | — |
| US1.3 | U4 | u4-auth | — |
| US2.1 | U1 | u1-rag-skeleton | — |
| US2.2 | U2 | u2-document-management | — |
| US2.3 | U2 | u2-document-management | — |
| US2.4 | U2 | u2-document-management | — |
| US2.5 | U2 | u2-document-management | — |
| US3.1 | U1; U3 | u1-rag-skeleton; u3-ai-answering | — |
| US3.2 | U1 | u1-rag-skeleton | — |
| US3.3 | U3 | u3-ai-answering | — |
| US3.4 | U1 | u1-rag-skeleton | — |
| US4.1 | U3 | u3-ai-answering | — |
| US4.2 | U3 | u3-ai-answering | — |
| US5.1 | U5 | u5-packaging | interface |
| US5.2 | U3; U4; U5 | u3-ai-answering; u4-auth; u5-packaging | — |

## 跨單元的故事

- **US3.1**：U1 用段落原文回答並附出處；U3 加上「外部 AI 依段落整理回答」。兩個單元都要涵蓋它的驗收條件：U1 負責出處與原文路徑，U3 負責整理後的回答。
- **US5.2**：U3 讓 OpenAI 金鑰只從環境變數讀取；U4 讓帳密只從環境變數或設定檔讀取；U5 提供不含真實值的範例檔，並確認機密不進版本控制。

## US5.1 怎麼被使用

US5.1 只對應到 U5（packaging）。Reached through: `interface`，它的使用者是依 README 在終端機執行啟動指令的開發者／demo 操作者（P1），沒有畫面。

## 畫面與元件歸屬

| 畫面／元件（mockups、interaction-spec） | 建置單元 |
|---|---|
| 主頁面雙欄版面、窄螢幕單欄版面 | U1 |
| DatabaseSelector | U1 |
| UploadPanel（上傳中、成功） | U1 |
| UploadPanel（格式、大小、無文字的錯誤） | U2 |
| ChatPanel、AnswerCard kb 樣式 | U1 |
| DocumentList、ConfirmDialog、刪除失敗與清單載入失敗 | U2 |
| AnswerCard ai、notice、error 樣式 | U3 |
| 登入頁 LoginForm、頁首的登出 | U4 |

## 各單元內的實作順序

- **U1**：服務骨架 → 知識庫（匯入、切段、向量化、檢索）→ 問答 kb 路徑 → 主頁面
- **U2**：伺服器端驗證 → 同名更新 → 清單與刪除 → 畫面錯誤狀態
- **U3**：LLMGateway → 依段落整理回答 → AI 備援 → 空資料庫提示 → 卡片樣式
- **U4**：帳密設定 → 登入與登入狀態 → 伺服器端保護 → 登入頁與登出
- **U5**：啟動指令 → 範例環境變數檔 → README

依團隊的測試規則，每完成一層就先寫該層的測試並執行。

## 涵蓋檢查

- 16 個故事全部都有對應的單元。
- 五個單元都至少對應一個故事。
- mockups 中的每個畫面與元件都有負責建置的單元。
