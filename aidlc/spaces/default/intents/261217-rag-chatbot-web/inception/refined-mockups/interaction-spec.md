# 互動規格

上游依據：`ideation/rough-mockups/wireframes.md`、`ideation/rough-mockups/user-flow.md`、`inception/user-stories/stories.md`、`inception/requirements-analysis/requirements.md`、`inception/practices-discovery/team-practices.md`

格式採元件規格範本。

---

## LoginForm（登入表單）

| Field | Value |
|---|---|
| Component | LoginForm |
| Description | 用預建帳號登入 |
| Category | input |

| State | Description | Trigger |
|---|---|---|
| default | 帳號欄聚焦 | 頁面載入 |
| loading | 按鈕「登入中…」並停用 | 送出 |
| error | 顯示「帳號或密碼不正確」，清空密碼 | 驗證失敗 |
| disabled | — | — |

| Requirement | Implementation |
|---|---|
| ARIA role | 原生 `<form>`；錯誤訊息 `role="alert"` |
| Keyboard interaction | Tab 依序：帳號 → 密碼 → 登入；Enter 送出 |
| Label | 可見的 `<label for>` |
| Focus management | 登入成功後，焦點移到問題輸入框 |

---

## DatabaseSelector（資料庫勾選）

| Field | Value |
|---|---|
| Component | DatabaseSelector |
| Description | 勾選一個或多個資料庫作為搜尋範圍 |
| Category | input |

| State | Description | Trigger |
|---|---|---|
| default | 三個都不勾，名稱後顯示文件數 | 頁面載入 |
| some-checked | 送出按鈕可用（若問題非空白） | 勾選 |
| none-checked | 送出停用，顯示提示 | 全部取消勾選 |

| Requirement | Implementation |
|---|---|
| ARIA role | `<fieldset>` + `<legend>搜尋範圍</legend>`，原生 checkbox |
| Keyboard interaction | Tab 進入，Space 切換 |
| Screen reader | 讀出「楓之谷，3 份文件，核取方塊，未勾選」 |

---

## UploadPanel（上傳區）

| Field | Value |
|---|---|
| Component | UploadPanel |
| Description | 選擇目標資料庫與檔案後上傳 |
| Category | input |

| State | Description | Trigger |
|---|---|---|
| disabled | 上傳按鈕停用 | 未選擇資料庫或檔案 |
| loading | 「上傳中…」，停用按鈕與檔案選擇 | 上傳開始 |
| success | 綠色 ✓「上傳成功」，5 秒後淡出；清單更新；檔案欄清空 | 伺服器回應成功 |
| partial | 黃色 ⚠ 列出沒有文字的頁碼（不自動消失） | 部分頁面無文字 |
| error | 紅色 ✕ 具體原因（不自動消失） | 驗證或擷取失敗 |

- 前端先檢查副檔名（.pdf、.txt、.md）與大小（20 MB 以內），伺服器端再驗證一次（NFR4）。
- 目標資料庫選單預設為空白「請選擇資料庫」。

| Requirement | Implementation |
|---|---|
| Label | 「上傳到」下拉、「選擇檔案」各有可見標籤 |
| Screen reader | 狀態訊息容器 `aria-live="polite"`，上傳結果會被宣告 |

---

## DocumentList（文件清單）

| State | Description | Trigger |
|---|---|---|
| populated | 依資料庫分組列出檔名與刪除按鈕 | 有文件 |
| empty | 該分組顯示「這個資料庫還沒有文件，請先上傳」 | 無文件 |

- 刪除按鈕的 `aria-label="刪除 guide.pdf"`。
- 按下刪除後開啟 ConfirmDialog。

## ConfirmDialog（刪除確認）

| Requirement | Implementation |
|---|---|
| ARIA role | `role="dialog"`，`aria-modal="true"`，`aria-labelledby` 指向標題 |
| Keyboard interaction | 開啟時焦點在「取消」；Tab 在對話框內循環；Esc 等同取消 |
| Focus management | 關閉後焦點回到觸發的刪除按鈕；刪除成功時回到該資料庫分組標題 |

- 點擊背景不會關閉對話框，這是破壞性操作的確認。

---

## ChatPanel（聊天區）

| State | Description | Trigger |
|---|---|---|
| empty | 「勾選資料庫後即可開始提問」 | 剛登入或重新整理 |
| loading | 「正在查詢…」；送出停用 | 送出問題 |
| answered | 新增回覆卡片並自動捲到最底 | 收到回應 |
| error | 錯誤卡片；送出恢復可用 | 逾時或失敗 |

- 送出後問題留在對話中，輸入框清空。
- Enter 送出，Shift+Enter 換行。
- 對話只存在頁面上，重新整理或登出就清空（FR3.5）。
- 前端在 30 秒後顯示逾時錯誤（FR4.4）。

| Requirement | Implementation |
|---|---|
| ARIA role | 對話清單 `role="log"`，`aria-live="polite"` |
| Label | 輸入框可見標籤「你的問題」 |
| Screen reader | 新回覆會被宣告；AI 回覆先讀出「此為 AI 回復」 |

## AnswerCard（回覆卡片）

| Variant | 內容 | 對應 |
|---|---|---|
| kb | 回答與出處清單；每筆出處有「顯示原文」切換鈕，以 `aria-expanded` 標示 | FR3.2 |
| ai | 回答，加上 ⚠「此為 AI 回復」與「僅供參考，非法律／醫療建議」 | FR4.1、FR4.2 |
| notice | ⓘ 系統提示，例如未納入查詢的資料庫 | FR3.7 |
| error | ✕ 錯誤訊息 | FR4.4 |

- 一次提問可能回傳 notice 加 kb，或 notice 加 ai。notice 顯示在前。

---

## 導覽與登入保護

- 未登入時開啟主頁面，導回登入頁（FR1.3）。
- 任何操作收到「未登入」回應時，前端導回登入頁並顯示「登入已逾時，請重新登入」（FR1.4）。
- 登出後清空頁面狀態，再導回登入頁（FR1.5）。
