# 意圖待辦清單 — RAG 與 Chatbot 網頁

上游依據：`ideation/intent-capture/intent-statement.md`（intent-statement）、`ideation/feasibility/feasibility-assessment.md`（feasibility-assessment）、`ideation/feasibility/constraint-register.md`（constraint-register）

優先順序方法：MoSCoW，加上價值優先的開發順序。

| 順序 | 項目 | MoSCoW | 相依 | 來源 |
|------|------|--------|------|------|
| IB-1 | 建立三個本地資料庫，並能在網頁上傳文件到指定資料庫（PDF、純文字、Markdown） | Must | 無 | intent-statement；constraint-register C-T1、C-T4 |
| IB-2 | 勾選一個或多個資料庫，只從勾選的資料庫檢索並回答，標明出處文件 | Must | IB-1 | intent-statement |
| IB-3 | 找不到相關度夠高的段落時，改由 OpenAI 回答，標註「此為 AI 回復」並附上「僅供參考，非法律／醫療建議」 | Must | IB-2 | intent-statement；constraint-register C-T3、C-R2 |
| IB-4 | 單一預建帳號登入，未登入不能使用 | Must | 無 | intent-statement；constraint-register C-R3 |
| IB-5 | 說明文件（安裝、設定 API 金鑰、執行、demo 步驟） | Must | IB-1～IB-4 | constraint-register C-O4 |
| IB-6 | 在畫面上調整相關度門檻 | Could | IB-3 | feasibility-assessment（門檻需實測調整） |
| IB-7 | 上傳進度顯示 | Could | IB-1 | scope-definition Q2 |
| IB-8 | 介面美化 | Could | IB-1～IB-4 | scope-definition Q2 |
| — | 使用者權限分級、註冊與第三方登入、雲端部署、Word 上傳 | Won't（這次） | — | intent-statement；constraint-register |

## 開發順序說明

1. IB-1 → IB-2：先讓「上傳 → 問答 → 出處」能 demo（價值最高）。
2. IB-3：接著補上 AI 備援與標註。
3. IB-4：登入與其他功能沒有相依，放在主流程之後加上。
4. IB-5：完成前補齊說明文件。
5. IB-6～IB-8：時間允許才做。
