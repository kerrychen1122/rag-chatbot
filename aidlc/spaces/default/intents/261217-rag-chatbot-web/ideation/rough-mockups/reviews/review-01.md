## Review

**Verdict:** READY
**Reviewer:** aidlc-product-lead-agent
**Date:** 2026-12-17
**Iteration:** 1
**Verdict Dictated:** no

### Findings

| ID | Severity | Location | Finding | Required action | Status |
|---|---|---|---|---|---|
| R-01 | Major | aidlc/spaces/default/intents/261217-rag-chatbot-web/ideation/rough-mockups/wireframes.md > 畫面 2：主頁面 > 狀態 | R-01 缺少「部分」狀態。使用者同時勾選多個資料庫、其中一個沒有文件，或一份 PDF 只有部分頁面能擷取文字時，畫面要顯示什麼完全沒有定義。user-flow.md 流程 3 只處理「勾選的資料庫完全沒有文件」（走 3b），沒處理「勾了兩個、其中一個是空的」。 | 在「狀態」補一條「部分」：例如回答出處旁提示「「勞基法」資料庫沒有文件，未納入查詢」；上傳部分頁面無文字時顯示「已上傳，但第 N 頁沒有可讀取的文字」。同步更新 user-flow.md 流程 3 的 Error paths。 | New |
| R-02 | Major | aidlc/spaces/default/intents/261217-rag-chatbot-web/ideation/rough-mockups/wireframes.md > 畫面 2：主頁面 > 上傳區（編號 4、5） | R-02 上傳的「載入中」與「成功」狀態沒有畫出來。「狀態」清單只寫了聊天的等待與錯誤；上傳按下後是否停用、是否有「上傳中…」、成功訊息長什麼樣（只在 user-flow.md 流程 2 提到「上傳成功」），主頁面草圖都沒表達。上傳是 IB-1 的核心，而且 PDF 擷取可能要數秒。 | 在主頁面「狀態」加入上傳的載入中（按鈕顯示「上傳中…」並停用）與成功（「上傳成功」並更新文件清單）。這不等於 IB-7 進度條，只是文字狀態。 | New |
| R-03 | Minor | aidlc/spaces/default/intents/261217-rag-chatbot-web/ideation/rough-mockups/wireframes.md > 資訊架構 與 user-flow.md 全文 | R-03 IB-5（說明文件）沒有出現在任何地方，讀者無法判斷是漏掉還是刻意不在畫面範圍。IB-1～IB-4 都有對應。 | 在資訊架構加一行：「IB-5 為說明文件，不屬於畫面，不在本草圖內」。 | New |
| R-04 | Minor | aidlc/spaces/default/intents/261217-rag-chatbot-web/ideation/rough-mockups/wireframes.md > 畫面 2：主頁面 > 編號 2、6 | R-04 「登出」不在 intent-backlog 的 IB-1～IB-5，屬於小幅新增；「Files in DB」清單顯示的是哪個資料庫（勾選的全部？上傳下拉選的那個？）也沒說明，非技術讀者會困惑。 | 註明登出是 IB-4 的附帶功能（或移除）；說明文件清單顯示的是「上傳下拉所選的資料庫」或「依資料庫分組」。 | New |
| R-05 | Minor | aidlc/spaces/default/intents/261217-rag-chatbot-web/ideation/rough-mockups/wireframes.md > 畫面 2：主頁面 > 無障礙 | R-05 無障礙說明未涵蓋上傳狀態訊息（編號 5）是否以 aria-live 宣告、登入成功後的焦點落點，以及勾選框的預設狀態（草圖預設勾了兩個，但沒說明剛登入時是全不勾還是記住上次選擇）。 | 補一句：上傳狀態訊息也用 aria-live；登入後焦點移到問題輸入框；註明勾選框的預設值。 | New |

### Summary

IB-1 到 IB-4 都有對應畫面與流程，沒有超出範圍的項目（權限、註冊、進度條、美化、調整門檻都沒出現），也與已確認的 Q1 到 Q6 答案一致，非技術讀者看得懂。主要缺口是「部分」狀態與上傳的載入中／成功狀態未定義，兩項都是 Major 但在上限（2 項）以內，補一兩行即可，不阻擋進入下一階段。判定：READY
