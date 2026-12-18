# 設計系統對應

上游依據：`ideation/rough-mockups/wireframes.md`、`inception/requirements-analysis/requirements.md`、`inception/practices-discovery/team-practices.md`（Code Style）

沒有既有的設計系統或品牌規範（rough-mockups Q4）。這次不使用外部 UI 套件，只用少量自訂 CSS 變數（Q3）。

## 色彩（design tokens）

| Token | 值 | 用途 | 對白色背景對比 |
|---|---|---|---|
| `--color-bg` | #F7F8FA | 頁面背景 | — |
| `--color-surface` | #FFFFFF | 卡片、面板 | — |
| `--color-text` | #1F2933 | 主要文字 | 15.4:1 |
| `--color-text-muted` | #52606D | 次要文字 | 6.5:1 |
| `--color-primary` | #1D4ED8 | 主按鈕、連結、焦點框 | 6.7:1 |
| `--color-ai-bg` | #FFF7E6 | AI 回復底色 | — |
| `--color-ai-border` | #B45309 | AI 回復左邊框、標註文字 | 5.0:1 |
| `--color-notice-bg` | #EEF2F7 | 系統提示底色 | — |
| `--color-success` | #15803D | 成功訊息 | 5.0:1 |
| `--color-warning` | #A16207 | 部分成功 | 4.9:1 |
| `--color-danger` | #B91C1C | 錯誤、刪除按鈕 | 6.0:1 |

- 所有狀態都同時用圖示與文字表達（✓ ⚠ ✕ ⓘ），不只靠顏色。

## 字型與間距

- 字型：系統字型堆疊，`"Noto Sans TC", "Microsoft JhengHei", system-ui, sans-serif`，基準 16px，行高 1.6。
- 標題：h1 20px／600，h2 16px／600。
- 間距刻度：4／8／16／24／32px。
- 圓角 8px；卡片陰影 `0 1px 2px rgba(0,0,0,.06)`。

## 元件對應

| 元件 | 原生 HTML | 備註 |
|---|---|---|
| 按鈕 | `<button>` | 主要按鈕實心藍；次要按鈕白底灰框；危險按鈕紅 |
| 勾選框 | `<input type="checkbox">` | 包在 `<fieldset>` 中 |
| 下拉選單 | `<select>` | — |
| 檔案選擇 | `<input type="file" accept=".pdf,.txt,.md">` | — |
| 對話框 | `<dialog>` | 使用原生 modal |
| 展開原文 | `<button aria-expanded>` 搭配段落 | — |

## 響應式斷點

| 寬度 | 版面 |
|---|---|
| ≥ 1024px | 左欄 320px 加右欄聊天 |
| < 1024px | 單欄；資料庫區塊在上方且可收合 |

- 互動元素最小 44×44px。
