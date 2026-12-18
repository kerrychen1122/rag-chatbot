# 無障礙檢查清單（WCAG 2.1 AA 目標）

上游依據：`inception/requirements-analysis/requirements.md`（NFR6）、`inception/user-stories/stories.md`（AC3.1.3）、`ideation/rough-mockups/wireframes.md`、`inception/practices-discovery/team-practices.md`

驗證方式：鍵盤實測、瀏覽器內建無障礙檢查（例如 Lighthouse）；不另做螢幕閱讀器實測（Q5）。

## 可感知

- [ ] 文字對比至少 4.5:1；UI 元件與焦點框至少 3:1（色碼見 design-system-mapping.md）。
- [ ] AI 回復、成功、警告、錯誤、提示都用「圖示 + 文字」表達，不只靠顏色（FR4.1）。
- [ ] 圖示加 `aria-hidden="true"`，意義由旁邊的文字傳達。
- [ ] 頁面宣告 `<html lang="zh-Hant">`。

## 可操作

- [ ] 所有功能只用鍵盤就能完成：登入、勾選、上傳、刪除、提問、展開原文、登出（AC3.1.3）。
- [ ] 每個互動元素都有可見焦點框（2px 主色外框），不使用 `outline: none`。
- [ ] Tab 順序依視覺順序：標題列 → 資料庫勾選 → 上傳區 → 文件清單 → 聊天輸入。
- [ ] 刪除對話框會鎖住焦點，Esc 關閉，關閉後焦點回到觸發元素。
- [ ] 沒有鍵盤陷阱。
- [ ] 互動元素至少 44×44px。

## 可理解

- [ ] 每個表單欄位都有可見的 `<label>`，不只用 placeholder。
- [ ] 錯誤訊息用文字說明原因與解法，例如「檔案超過 20 MB 上限」。
- [ ] 送出問題、上傳、刪除都必須由使用者明確操作，不會自動送出。

## 穩健

- [ ] 標題層級：登入頁 h1；主頁面 h1 網站名，h2 依序為「資料庫」「聊天」。
- [ ] Landmark：`header`（標題列）、`nav` 或 `aside`（資料庫區）、`main`（聊天區）。
- [ ] 動態內容：聊天紀錄用 `role="log"` 加 `aria-live="polite"`；上傳結果用 `aria-live="polite"`；登入錯誤用 `role="alert"`。
- [ ] 可收合區塊用 `aria-expanded`；對話框用 `role="dialog"` 加 `aria-modal`。
