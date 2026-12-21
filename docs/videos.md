# 從你的電腦加入 YouTube 影片

[← 回到 README](../README.md)

YouTube 會封鎖大部分雲端主機（包括 Render）的 IP，所以線上網站自己讀不到影片字幕。這部分改由你的電腦處理：家用網路不會被擋，讀到的內容再傳回網站，存法和網站自己讀的影片完全相同。

## 方式一：worker（建議）

在網站照常貼網址。網站讀不到的影片（被 YouTube 擋，或影片沒有字幕）會排進佇列；你電腦上的 worker 每 15 秒問網站一次有沒有新工作，處理完就傳回去，影片會自動出現在清單。

```
網站（Render）                         你的電腦（worker）
 貼網址 → 讀不到 → 排進佇列   ←── 每 15 秒：有工作嗎？（只往外連）
                              ──→ 工作：影片 X
                                      讀字幕，或下載音訊 → Whisper（GPU）轉逐字稿
 存成影片、從佇列移除          ←── 逐字稿＋時間點
```

- worker 只會**往外**連網站：不需要固定 IP、路由器 Port Forwarding、公開你的 IP 或 Cloudflare Tunnel。
- 同一個工作只會被領走一次（資料庫以「`status = 'queued'` 才改成處理中」一步完成，SQLite 和 PostgreSQL 都適用）。worker 中途關掉時，工作 30 分鐘後會退回佇列重做，最多 2 次。
- 沒有排隊工作時，worker 的詢問不會查資料庫（網站記在記憶體裡），Neon 資料庫可以照常休眠。
- 每個帳號最多 5 部影片同時排隊。影片管理視窗會顯示每部的狀態（排隊中／處理中／失敗與原因）和 worker 是否在線，可以取消或移除。

設定步驟：

1. 產生一組通行碼（至少 32 個字元）：
   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```
2. 在 Render 的 **Environment** 加上 `WORKER_TOKEN`＝這組通行碼；也寫進你電腦專案的 `.env`（`WORKER_TOKEN=...`）。沒設定時網站維持原本行為（被擋就顯示錯誤）。
3. 安裝 worker 需要的套件（含本機 Whisper 和 CUDA 函式庫，約 2 GB，不用另外安裝 CUDA）：
   ```powershell
   pip install -r requirements-whisper.txt
   ```
4. 啟動 worker（第一次會下載 Whisper 模型，約 3 GB）：
   ```powershell
   python tools/import_video.py --worker --site https://rag-chatbot-byg2.onrender.com
   ```

## 方式二：一次加一部

```powershell
python tools/import_video.py "https://www.youtube.com/watch?v=..." --kb 勞基法 --site https://rag-chatbot-byg2.onrender.com
```

用你的帳號登入（從 `RAG_USERNAME`／`RAG_PASSWORD` 讀取，沒設定時會詢問，密碼輸入不顯示），加到 `--kb` 指定的資料庫。`--site` 也可以用 `RAG_SITE` 設定，省略時是本機 `http://127.0.0.1:8765`。

## 兩種方式共通

1. 先讀影片字幕（中文優先，其次英文）。有字幕就直接用。
2. 沒有字幕（或加上 `--audio`）：用 yt-dlp 下載音訊，由 **本機 Whisper**（faster-whisper，模型預設 `large-v3`）在你的 NVIDIA GPU 上轉成逐字稿，**不花錢**。每句話都有自己的時間點；中文會提示 Whisper 用繁體字和標點。RTX 4070 Ti 上 1 分鐘的影片約 6 秒轉完。
   - 沒有可用的 GPU 時自動改用 CPU（較慢）。`WHISPER_MODEL` 可換模型：`large-v3-turbo` 稍快、檔案較小（約 1.6 GB），但中文同音字錯得多（例如「橄欖球式」寫成「橄欖求是」、「身側」寫成「深側」），所以預設用 `large-v3`；`small` 更快、更不準，`WHISPER_DEVICE=cpu` 強制用 CPU。
   - 也可以加 `--engine openai`（或 `TRANSCRIBE_ENGINE=openai`）改用 OpenAI 轉錄：需要 `OPENAI_API_KEY`，依音訊長度計費，模型預設 `gpt-transcribe`（`TRANSCRIBE_MODEL` 可換），音訊切成每段 60 秒。
   - `--lang zh` 可提示語言。
3. 轉錄的音訊長度會隨逐字稿一起上傳，網站的使用量儀表板以「影片轉錄」列出：本機 Whisper 記為 US$0；OpenAI 依公開的每分鐘價格估算（見 `app/config.py` 的 `TRANSCRIBE_USD_PER_MINUTE`），實際金額以 OpenAI 帳單為準。
- yt-dlp 若顯示找不到 JavaScript 執行環境的警告，目前仍可下載；日後 YouTube 改版導致下載失敗時，依 yt-dlp 說明安裝 Deno 即可。
- 下載 YouTube 影片內容可能違反 YouTube 服務條款，請只用於你有權使用的影片。
