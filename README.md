# RAG 知識問答網頁

[![tests](https://github.com/kerrychen1122/rag-chatbot/actions/workflows/test.yml/badge.svg)](https://github.com/kerrychen1122/rag-chatbot/actions/workflows/test.yml)

上傳自己的文件建立知識庫，用聊天的方式提問：Chatbot 只根據你勾選的資料庫回答並附上出處，資料庫裡找不到時才改由 AI 回答，並清楚標註「此為 AI 回復」。

**線上展示**：<https://rag-chatbot-byg2.onrender.com/>（Render 免費方案，閒置後第一次開啟需等 30～60 秒喚醒）

## 畫面

| 口語提問也找得到法條，附出處 | 找不到時由 AI 回答並標註 |
|---|---|
| ![資料庫回答](docs/screenshots/kb-answer.png) | ![AI 備援](docs/screenshots/ai-fallback.png) |
| **YouTube 影片：沒有字幕時由本機 Whisper 轉錄** | **逐字稿：點時間跳到影片那一秒** |
| ![影片](docs/screenshots/videos.png) | ![逐字稿](docs/screenshots/transcript.png) |
| **新聊天室的建議問題** | **管理後台：帳號與用量** |
| ![建議問題](docs/screenshots/suggestions.png) | ![管理後台](docs/screenshots/admin.png) |

## 重點

- **混合檢索＋重新排序**：關鍵詞與 OpenAI 語意向量各佔一半計算相關度，再由 AI 為候選段落評分重新排序，最好的 4 段才交給 AI 回答。
- **有根據的回答**：附檔名、頁碼或影片時間點，點開出處會標出依據的句子；相關度不夠就不硬答，改由 AI 回答並標註。
- **文件與影片**：支援 PDF、Word、TXT、MD 與照片；YouTube 影片沒有字幕時，由你電腦上的 worker 用 Whisper 轉成逐字稿。
- **帳號與資安**：資料依帳號隔離，密碼雜湊保存，擋密碼猜測，嚴格的安全標頭與 CSP。
- **測試與部署**：300 多個自動化測試（含瀏覽器測試），GitHub Actions 全部通過才部署到 Render，資料存在 Neon PostgreSQL。

## 架構

```mermaid
flowchart LR
    U["瀏覽器<br/>聊天室・語音 Chatbot"] -->|"HTTPS / NDJSON 串流"| API["FastAPI<br/>登入保護・請求編號"]
    API --> RW["查詢改寫<br/>（追問補全）"]
    RW --> S["混合檢索<br/>關鍵詞 + 語意向量"]
    S --> RR["AI 重新排序"]
    RR -->|"達門檻"| G["依資料回答<br/>附出處"]
    RR -->|"未達門檻"| F["AI 備援<br/>標註此為 AI 回復"]
    G --> OA["OpenAI<br/>gpt-4o-mini・embeddings"]
    F --> OA
    RW --> OA
    RR --> OA
    S --> DB[("資料庫<br/>Neon PostgreSQL／SQLite")]
    API --> DB
```

文字說明：瀏覽器把問題送到 FastAPI → 必要時由 AI 改寫查詢 → 用關鍵詞與語意向量找出候選段落 → AI 重新排序 → 達到門檻就根據段落回答並附出處，否則由 AI 回答並標註 → 回答以串流逐字傳回瀏覽器。

**技術**：Python、FastAPI、SQLAlchemy Core、scikit-learn（TF-IDF）、OpenAI API、原生 JavaScript／CSS、Docker、Render、Neon PostgreSQL。

## 在本機執行

需要 Python 3.10 以上。在專案資料夾的 PowerShell 執行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

在 `.env` 填好 `APP_ACCOUNTS`（登入帳號）、`SESSION_SECRET`（一串長隨機字元）與 `OPENAI_API_KEY`，然後啟動：

```powershell
python run.py
```

用瀏覽器開啟 <http://127.0.0.1:8765>。

## 更多說明

| 文件 | 內容 |
|---|---|
| [功能與運作方式](docs/features.md) | 每個功能的細節、問答流程、使用限制 |
| [設定與部署](docs/deployment.md) | 所有環境變數、Docker、部署到 Render 與 Neon |
| [從你的電腦加入 YouTube 影片](docs/videos.md) | 影片佇列與 worker、本機 Whisper 轉錄 |
| [開發、測試與 CI/CD](docs/development.md) | 專案結構、自動化測試、檢索品質評估、CI/CD、除錯方式 |
