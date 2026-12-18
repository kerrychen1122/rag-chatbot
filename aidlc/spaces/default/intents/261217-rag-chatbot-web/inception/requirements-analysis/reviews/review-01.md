## Review

**Verdict:** READY
**Reviewer:** aidlc-product-lead-agent
**Date:** 2026-12-17
**Iteration:** 1
**Verdict Dictated:** no

### Findings

| ID | Severity | Location | Finding | Required action | Status |
|---|---|---|---|---|---|
| R-01 | Major | aidlc/spaces/default/intents/261217-rag-chatbot-web/inception/requirements-analysis/requirements.md > FR3 驗收（第二條 Given/When/Then） | 意圖聲明的成功指標寫明：只勾選甲庫、問只有乙庫才有答案的問題時，必須「走 AI 備援並標註」。FR3 的驗收只寫「回答不得引用心臟病文件」，沒有要求走 AI 備援，QA 無法驗證這個關鍵情境（也可能被實作成直接回「找不到」）。 | 把驗收改為：Then 回覆不引用心臟病文件，改由外部 AI 回答，並帶有「此為 AI 回復」與「僅供參考，非法律／醫療建議」。 | New |
| R-02 | Major | aidlc/spaces/default/intents/261217-rag-chatbot-web/inception/requirements-analysis/requirements.md > FR3.2 / FR4.5 | 沒有說明「依找到的段落產生回答」由誰產生。若由 OpenAI 產生，FR4.5「可以包含問題和段落」與 FR4 的「資料庫回答不標 AI」會互相混淆；FR4.5 用「可以」，無法判定通過或失敗。另外也沒說明 OpenAI 金鑰缺失或無效時的行為（只涵蓋逾時與無法連線）。 | 明確寫出：資料庫回答的產生方式（由本地擷取原文摘錄，或呼叫 OpenAI 但不加 AI 標註）；FR4.5 改成可測的句子；FR4.4 的錯誤情境加入「金鑰缺失或被拒」，顯示同一則錯誤訊息。 | New |
| R-03 | Minor | requirements.md > FR3.7 與 FR4 | 勾選的資料庫全部沒有文件時，FR4 要走 AI 備援，FR3.7 只定義「部分資料庫沒有文件」的提示，全部皆空時是否也顯示該提示未說明。 | 補一句：全部皆空時，同樣顯示「未納入查詢」提示並走 AI 備援。 | New |
| R-04 | Minor | requirements.md > NFR4 | 「提問內容不可空白」在伺服器端驗證，但沒有對應的功能需求或錯誤訊息文字，也沒有長度上限。 | 在 FR3 補上空白提問的前端行為與訊息，並訂提問長度上限（例如 2000 字）。 | New |
| R-05 | Minor | requirements.md > FR1.4 與 questions Q6 | FR1.4 寫「維持到登出；閒置 8 小時失效」，Q6 另寫「關閉瀏覽器前都維持」，兩者在「關閉瀏覽器後是否仍登入」上不一致。 | 以一句話定案，例如「關閉瀏覽器後仍維持登入，直到登出或閒置 8 小時」。 | New |

### Summary

可追溯性良好：traceability.json 的 FR／NFR 編號與 requirements.md 完全一致、kind 與 of 正確，Q1–Q8 都已落入需求，也涵蓋範圍文件與意圖聲明的主要項目。兩項 Major（資料庫範圍驗收缺少備援、答案產生者與金鑰缺失情境不明）各有清楚的暫行做法且不阻擋實作，共 2 項，未超過門檻，因此判定可進入下一階段；建議今天先補完這兩項。

READY
