# 範圍文件 — RAG 與 Chatbot 網頁

上游依據：`ideation/intent-capture/intent-statement.md`（intent-statement）、`ideation/feasibility/feasibility-assessment.md`（feasibility-assessment）、`ideation/feasibility/constraint-register.md`（constraint-register）

## 範圍內（第一版）

| 能力 | 說明 | 來源 |
|------|------|------|
| 三個本地資料庫 | 楓之谷遊戲文件、勞基法文件、心臟病相關文件各一個 | intent-statement；constraint-register C-T1 |
| 網頁上傳文件 | 上傳 PDF、純文字、Markdown 到指定的資料庫 | intent-statement；constraint-register C-T4 |
| 勾選資料庫 | 可以勾選一個或多個資料庫 | intent-statement |
| 依勾選資料庫問答並附出處 | 只從勾選的資料庫找答案，回覆標明出自哪份文件 | intent-statement |
| AI 備援與標註 | 找不到相關度夠高的段落時，改由 OpenAI 回答，標註「此為 AI 回復」並附上「僅供參考，非法律／醫療建議」 | intent-statement；constraint-register C-T3、C-R2 |
| 單一帳號登入 | 一個預先建立好的帳號，登入後才能使用 | intent-statement；constraint-register C-R3 |
| 交付物 | 本機可 demo 的網頁、原始碼、說明文件 | constraint-register C-O4 |

## 範圍外（第一版不做）

| 項目 | 原因 | 來源 |
|------|------|------|
| 使用者權限分級 | 你已確認第一版不做 | intent-statement |
| 註冊與第三方登入 | 登入只需要單一預建帳號 | intent-statement |
| 雲端部署 | 只在本機執行 | constraint-register C-T2 |
| Word（.docx）等其他上傳格式 | 為了今天完成，先支援 PDF、純文字、Markdown | constraint-register C-T4 |

## 加分項（時間允許才做）

- 介面美化
- 在畫面上調整「找不到答案」的相關度門檻
- 上傳進度顯示

## 範圍與時程驗證

- 期限是今天（constraint-register C-O1）。可行性評估認為技術可行但時程緊（feasibility-assessment），因此只把主流程列為必要，其餘列為加分項。
- 開發順序採價值優先：先讓「上傳 → 問答 → 出處」能 demo，再補 AI 備援，最後加上登入。

## 價值流

```mermaid
flowchart LR
  A["登入"] --> B["上傳文件到指定資料庫"]
  B --> C["勾選一個或多個資料庫"]
  C --> D["提出問題"]
  D --> E{"勾選的資料庫中有相關段落?"}
  E -- "有" --> F["回答並標明出處文件"]
  E -- "沒有" --> G["改由外部 AI 回答"]
  G --> H["標註此為 AI 回復與僅供參考提醒"]
```

<!-- Text fallback: 使用者登入後，把文件上傳到指定資料庫，勾選一個或多個資料庫並提問。若勾選的資料庫中有相關段落，就回答並標明出處文件；若沒有，就改由外部 AI 回答，並標註「此為 AI 回復」與「僅供參考」提醒。 -->
