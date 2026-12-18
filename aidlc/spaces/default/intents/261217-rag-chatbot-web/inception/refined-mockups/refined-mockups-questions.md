# 精修畫面設計 — 問題

上游依據：`ideation/rough-mockups/wireframes.md`、`ideation/rough-mockups/user-flow.md`、`inception/user-stories/stories.md`、`inception/requirements-analysis/requirements.md`、`inception/practices-discovery/team-practices.md`

---

## Q1. [設計師] 刪除文件要不要先確認？

A. 要：按刪除後跳出確認對話框（「確定刪除 X？刪除後無法復原」），確認才刪
B. 不確認，直接刪除
C. 刪除後提供「復原」
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：刪除不可復原，確認對話框是最簡單的防呆）

## Q2. [設計師] 出處要顯示到什麼程度？

A. 顯示檔名與所屬資料庫；PDF 另外顯示頁碼；可展開看引用的段落原文
B. 只顯示檔名
C. 顯示檔名與段落原文，不能收合
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：demo 時能展開原文最有說服力，預設收合不佔版面；也補上故事審查 R-04 的開放問題）

## Q3. [設計師] 視覺樣式怎麼定？

A. 簡潔中性：淺色背景、單一主色（藍）、AI 回復用琥珀色底加圖示；不使用外部 UI 套件，以少量自訂 CSS 實作
B. 使用現成 UI 套件（例如 Bootstrap）
C. 深色主題
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：無品牌規範；少依賴、好維護；AI 回復有醒目但不刺眼的區隔）

## Q4. [設計師] 要支援哪些螢幕寬度？

A. 桌機（1024px 以上）兩欄；平板與手機（1023px 以下）單欄，資料庫面板在上方且可收合
B. 只做桌機
C. 三種斷點各自設計
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：與粗略草圖一致，demo 用電腦，手機能正常顯示即可）

## Q5. [設計師] 無障礙要做到什麼程度？

A. 以 WCAG 2.1 AA 為目標：對比度、鍵盤操作、可見焦點、表單標籤、aria-live 宣告新回覆與上傳結果；不另做螢幕閱讀器實測
B. 只做鍵盤操作
C. 完整 AA 並實測螢幕閱讀器
D. 尚未定義
X. Other (please specify)

[Answer]: A（推薦答案：延續粗略草圖的基本無障礙決定，加上對比度與焦點，成本低）

---

## Consolidated Summary Confirmation

- 刪除文件（Q1，推薦）：先跳確認對話框，確認後才刪除
- 出處（Q2，推薦）：顯示檔名與資料庫，PDF 加頁碼，可展開看引用原文
- 視覺樣式（Q3，推薦）：簡潔中性、主色藍、AI 回復琥珀色底加圖示，自訂 CSS，不用外部 UI 套件
- 螢幕寬度（Q4，推薦）：桌機兩欄，窄螢幕單欄且資料庫面板可收合
- 無障礙（Q5，推薦）：以 WCAG 2.1 AA 為目標，不做螢幕閱讀器實測

Does this all look correct before I generate the artifact?

- Looks correct
- Request changes

[Answer]: Looks correct
