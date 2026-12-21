# RAG 知識問答網頁

[![tests](https://github.com/kerrychen1122/rag-chatbot/actions/workflows/test.yml/badge.svg)](https://github.com/kerrychen1122/rag-chatbot/actions/workflows/test.yml)

上傳自己的文件建立知識庫，用聊天的方式提問：Chatbot 只根據你勾選的資料庫回答並附上出處，資料庫裡找不到時才改由 AI 回答，並清楚標註「此為 AI 回復」。

**線上展示**：<https://rag-chatbot-byg2.onrender.com/>（Render 免費方案，閒置後第一次開啟需等 30～60 秒喚醒）

## 重點

- **混合檢索＋重新排序**：關鍵詞（中文雙字詞、TF-IDF）與 OpenAI 語意向量各佔一半計算相關度；追問會先由 AI 改寫成完整查詢，候選段落再由 AI 評分重新排序，最好的幾段才交給 AI 回答。
- **有根據的回答**：回答逐字串流，附上檔名、頁碼或影片時間點，點開出處會以黃底標示所依據的句子；低於相關度門檻就不硬答，改由 AI 備援並標註。
- **多帳號與權限**：帳號、資料庫、聊天室與紀錄依帳號隔離；密碼以 PBKDF2 雜湊；管理後台可管理帳號，主帳號受保護不可刪除。
- **瀏覽器端防護**：登入 cookie 為 HttpOnly、SameSite=Strict，線上只走 HTTPS（加 HSTS）；嚴格的 Content-Security-Policy 只允許網站自己的 script 與樣式，另有防 iframe 嵌入、防檔案類型誤判等安全標頭。
- **可觀測性**：每個請求都有請求編號，瀏覽器主控台與伺服器紀錄互相對應；使用量儀表板估算 token 與費用。
- **自動化測試**：約 200 個 pytest 測試、行覆蓋率 90% 以上，OpenAI 以替身取代（不需金鑰、不產生費用）；每次 push 由 GitHub Actions 在 SQLite 與 PostgreSQL 上各跑一次，並建置 Docker 映像做冒煙測試、掃描金鑰與套件漏洞，全部通過才部署到 Render，部署後再檢查線上網站。
- **部署**：Docker 映像（非 root 執行、健康檢查），部署在 Render，資料存在 Neon PostgreSQL；本機則用 SQLite。

## 畫面

| 口語提問也找得到法條，附出處 | 找不到時由 AI 回答並標註 |
|---|---|
| ![資料庫回答](docs/screenshots/kb-answer.png) | ![AI 備援](docs/screenshots/ai-fallback.png) |
| **YouTube 影片：沒有字幕時由本機 Whisper 轉錄** | **逐字稿：點時間跳到影片那一秒** |
| ![影片](docs/screenshots/videos.png) | ![逐字稿](docs/screenshots/transcript.png) |
| **新聊天室的建議問題** | **管理後台：帳號與用量** |
| ![建議問題](docs/screenshots/suggestions.png) | ![管理後台](docs/screenshots/admin.png) |

截圖於 2026-12-21 在本機拍攝：勞基法全文來自全國法規資料庫，影片是公開的衛教短片。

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

文字說明：瀏覽器把問題送到 FastAPI → 必要時由 AI 改寫查詢 → 在資料庫中用關鍵詞與語意向量找出候選段落 → AI 重新排序 → 達到門檻就根據段落回答並附出處，否則由 AI 備援回答並標註 → 回答以串流逐字傳回瀏覽器。

**技術**：Python 3.14、FastAPI、SQLAlchemy Core、scikit-learn（TF-IDF）、OpenAI API、原生 JavaScript／CSS（無前端框架）、Docker、Render、Neon PostgreSQL。

## 功能詳細

- **分帳號、自建資料庫**：每個帳號有自己的資料庫和文件，彼此看不到。資料庫由使用者自行新增、刪除（每個帳號最多 3 個，名稱不可重複），登出再登入後仍然存在。每個資料庫有自己的管理視窗，分成「📄 文件」「🎬 影片」「⚙ 設定」三塊：文件可上傳 PDF、Word（.docx）、TXT、MD，以及 JPG／PNG／WEBP 照片（照片由 OpenAI 讀出文字與內容後建立索引，需要金鑰）（原始檔也會保存，點檔名即可開啟）；影片可貼上 YouTube 網址，系統讀取影片字幕建立索引（每個資料庫最多 30 部；沒有字幕的影片，或部署在雲端時被 YouTube 封鎖，會排進佇列，由你電腦上的 worker 讀字幕或用本機 Whisper 轉成逐字稿，見下方「從你的電腦加入 YouTube 影片」）。影片旁的「逐字稿」按鈕可看完整逐字稿，點時間即從該處播放，也能一鍵複製全文；設定可調整這個資料庫的相關度門檻，以及「無資料時用 AI 回復」開關。
- **聊天室與對話紀錄**：在左側資料庫下方的「💬 聊天室」區塊自行新增聊天室（每個帳號最多 4 個，新聊天室預設不勾選任何資料庫），點選聊天室後可在底下勾選這個聊天室要查詢的資料庫（可多選），也可以改名或刪除。聊天室是對話視窗樣式（你的問題在右、Chatbot 在左，附時間）。紀錄以日期為單位（台灣時間）：左側「📅 聊天紀錄」列出有對話的日期，點一下就看那天的紀錄；新問題一律記在今天，同一天內可以接著追問（會參考最近 20 輪問答）。每天的紀錄可以用「刪除這天紀錄」刪除。日期列表上方的搜尋框可以搜尋所有聊天室、所有日期的紀錄，點結果會跳到那則訊息並標示出來。
- **推薦問題**：聊天室當天還沒對話時，最上方會排出 3～5 個建議問題（AI 依勾選的各資料庫內容產生，輪流挑選），點一下就直接提問。文件或影片有變動時會自動重新產生。
- **查詢改寫與重新排序**：追問（例如「那要怎麼預防？」）會先由 AI 改寫成完整的問題並補上關鍵詞再搜尋；搜尋出的 10 段候選內容，再由 AI 依「對回答有多大幫助」評 0～10 分重新排序，最好的 4 段才交給 AI 回答。回答上方會註明改寫後的查詢，出處會顯示 AI 評分。
- **逐字串流**：回答會像打字一樣一個字一個字出現，不必等整段生成完。
- **追問建議**：每個回答下方會提供 3 個「你可能還想問」的問題，點一下就直接提問。
- **語意向量搜尋**：除了關鍵詞比對，也用 OpenAI 向量（`text-embedding-3-small`）比對語意，問法不同也找得到（例如「胸口悶痛」找到「心絞痛」的段落）。相關度 = 0.5 × 關鍵詞 + 0.5 × 語意；沒有金鑰時只用關鍵詞。舊文件會在啟動時自動補建向量。
- **附出處與亮點**：回答會附上出處（檔名、資料庫、PDF 頁碼；影片則附上時間點）。點開出處，回答所依據的句子會以黃底標示，問題中的關鍵詞加底線；並顯示相關度的關鍵詞／語意分數，以及「開啟原檔第 N 頁」「從該時間點播放」等連結。
- **📊 使用量儀表板**：右上角「使用量」可以看最近 7／14／30 天的提問數、語音提問數、資料庫回答率、AI token 用量、預估費用（依公開價格估算，以 OpenAI 帳單為準），以及每日提問與費用圖表。
- **AI 備援**：資料庫中找不到相關答案時，改由 OpenAI 回答。這類回覆下方會標註「⚠ 此為 AI 回復」。可在每個資料庫的設定中關閉；同時勾選多個資料庫時，只要其中一個關閉，就只回覆「找不到相關答案」。
- **🎤 語音 Chatbot**：按「🎤 Chatbot」後，可以用麥克風說話提問，系統會用自然的 AI 語音回答；它說話時可以直接開口打斷，它會立刻停下來聽你說。語音問答會存進目前聊天室的對話紀錄。聆聽時畫面下方有隨聲音跳動的麥克風波形。建議戴耳機，避免麥克風收到喇叭的聲音。這個功能使用瀏覽器內建的語音辨識與語音合成，請用 Chrome 或 Edge，並允許網站使用麥克風。
- **日期時間與天氣**：AI 回答時知道台灣現在的日期、星期與時間；問到天氣時，會向 Open-Meteo（免費、不需金鑰）查詢台灣 22 個縣市目前的天氣與未來 7 天預報，回覆下方會標註資料來源。
- **管理員後台**：管理員帳號右上角有「🛠 管理後台」，可以看每個帳號的資料庫數、提問數、預估費用與最後登入時間，並新增帳號、重設密碼、停用／啟用帳號、設定管理員、刪除帳號（連同其所有資料）。停用或刪除的帳號會立刻被登出。主帳號（🔒）不能被刪除、停用或取消管理員。
- **登入保護**：帳號存在資料庫裡，密碼以 PBKDF2 雜湊保存，新密碼至少 8 個字。未登入時，所有頁面與 API 都會被擋下；閒置 8 小時後自動登出。
- **擋密碼猜測**：同一個帳號從同一個來源 15 分鐘內打錯 5 次，或同一個來源 15 分鐘內打錯 20 次（不論哪個帳號），就暫停登入到 15 分鐘的期間過去，畫面會說還要等幾分鐘。刻意不只用帳號鎖：否則任何知道你帳號名稱的人，都能故意打錯密碼把你鎖在門外。

## 需求

- Python 3.10 以上

## 安裝

在專案根目錄的 PowerShell 中執行：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

接著編輯 `.env`：

| 變數 | 說明 |
|---|---|
| `APP_ACCOUNTS` | 登入帳號（必填）。每組為 `帳號代號\|帳號\|密碼`，以分號分隔，例如 `acct1\|admin\|你的密碼1;acct2\|admin\|你的密碼2`。帳號代號不要更改，各帳號的資料庫都記在它底下。多個帳號可以用同一個帳號名稱，以「帳號＋密碼」組合判斷是哪個帳號。**只在第一次啟動（資料庫還沒有任何帳號）時匯入**；之後在管理後台新增、刪除帳號與改密碼，`.env` 不會再被讀取，刪掉的帳號重啟後也不會回來。第一組是🔒主帳號：永遠是管理員，不能被刪除、停用或取消管理員，密碼也只有主帳號自己能改 |
| `DATABASE_URL` | 資料庫連線。留空＝本機 `data/app.db`（SQLite）。要改用正式或雲端資料庫時，填 SQLAlchemy 連線字串，例如 `postgresql+psycopg://使用者:密碼@主機:5432/資料庫名稱`，並另外安裝該資料庫的驅動（PostgreSQL 為 `pip install "psycopg[binary]"`），資料表會在啟動時自動建立 |
| `SESSION_SECRET` | 一串很長的隨機字元，用來簽署登入狀態 |
| `BEHIND_PROXY` | 網站前面有代理伺服器（Render 有），登入次數限制才讀 `X-Forwarded-For` 取得使用者來源，並取最後一個（代理伺服器自己加上的，使用者偽造不了）。留空時：在 Render 上自動開啟，本機自動關閉；沒有代理時千萬不要開，否則任何人都能自己挑來源繞過限制 |
| `HTTPS_ONLY` | 登入 cookie 只走 HTTPS，並送出 HSTS 標頭。留空時：在 Render 上（有 `RENDER` 環境變數）自動開啟，本機自動關閉。本機用 `http://` 開啟時千萬不要設成 `true`，否則會登不進去 |
| `OPENAI_API_KEY` | OpenAI 金鑰。沒有填也能用資料庫問答，只是回答會直接列出段落原文，也沒有 AI 備援 |
| `OPENAI_MODEL` | 預設 `gpt-4o-mini` |
| `RELEVANCE_THRESHOLD` | 新資料庫的相關度門檻預設值（0～1）。每個資料庫可在「管理 → 設定」中個別調整 |

`.env` 已列在 `.gitignore` 中，金鑰與密碼不會進入版本控制。

## 啟動（一個指令）

```powershell
python run.py
```

啟動後用瀏覽器開啟 <http://127.0.0.1:8765>。

## 用 Docker 部署

需要先安裝 Docker（Windows／Mac 裝 Docker Desktop，Linux 裝 Docker Engine 與 compose 外掛）。

1. 準備 `.env`：複製 `.env.example` 為 `.env` 並填入帳號、`OPENAI_API_KEY`，**一定要設定 `SESSION_SECRET`**（否則容器每次重啟大家都會被登出）。`.env` 不會被打包進映像，只在啟動時讀取。
2. 在專案資料夾執行：

   ```powershell
   docker compose up -d --build
   ```

3. 用瀏覽器開啟 <http://127.0.0.1:8765>（雲端主機則是 `http://主機IP:8765`）。

常用指令：

| 做什麼 | 指令 |
|---|---|
| 看執行紀錄 | `docker compose logs -f` |
| 停止 | `docker compose down` |
| 改了程式後重新部署 | `docker compose up -d --build` |
| 看狀態（含健康檢查） | `docker compose ps` |

說明：

- **資料保存**：帳號、資料庫、文件與聊天紀錄都在 `data/app.db`，`compose.yaml` 把主機的 `data/` 資料夾掛進容器，所以 `down`、重建映像都不會遺失。搬到別台主機時，把 `data/` 資料夾一起複製過去即可（先 `docker compose down` 再複製）。
- **備份**：停止容器後複製 `data/app.db`。
- **換連接埠**：改 `compose.yaml` 中 `ports` 左邊的數字，例如 `"80:8765"`。
- **資料夾權限**：容器啟動時會自動把資料夾（`DATA_DIR`）的擁有者改成 UID 10001 的一般使用者，再以該使用者執行程式，Linux 主機與 Render 磁碟都不必手動 `chown`。
- **放上網路要用 HTTPS**：瀏覽器只允許 `localhost` 或 HTTPS 網站使用麥克風，沒有 HTTPS 時「🎤 Chatbot」語音對話無法使用。可在前面加 Caddy／Nginx 反向代理並設定憑證，或使用會自動提供 HTTPS 的平台（如 Render，需另外加購永久磁碟掛在 `/app/data`）。
- **只開放需要的埠**：雲端主機的防火牆只開 80／443（或 8765），不要開放其他埠。

## 部署到 Render

Render 會直接從 GitHub 讀取程式並用 `Dockerfile` 建置，自動提供 HTTPS 網址。免費方案的容器檔案會在休眠或重新部署後清空，所以資料改存到 Neon 的免費 PostgreSQL，網站與資料庫都不用錢。

### 1. 建立 Neon 資料庫

1. 到 <https://neon.tech> 註冊並建立專案（Region 選離 Render 近的，例如 Singapore）。
2. 在專案的 **Connect** 複製連線網址（`postgresql://…?sslmode=require`）。這串網址含密碼，只貼在 Render 與搬移工具裡，不要提交到 git。

### 2.（可選）把本機資料搬到 Neon

在專案資料夾執行，依提示貼上連線網址，並為每個帳號設定新的強密碼（輸入時不會顯示）：

```powershell
.venv\Scripts\python.exe tools\migrate_to_postgres.py
```

會複製帳號、資料庫、文件（含原始檔與向量）、聊天室、聊天紀錄與用量紀錄。目標資料庫已有資料時會停止，避免重複匯入。不搬的話，Render 第一次啟動會依 `APP_ACCOUNTS` 建立帳號，其他都是空的。

### 3. 建立 Render 網站

1. 用 GitHub 帳號登入 <https://render.com>，按 **New → Web Service**，選這個倉庫。
2. 設定：**Language** 選 Docker、**Branch** 選 `main`、**Region** 選 Singapore、**Instance Type** 選 Free。
3. **Environment Variables**（自己在 Render 畫面上貼，不要寫進程式）：

   | 名稱 | 值 |
   |---|---|
   | `DATABASE_URL` | Neon 的連線網址 |
   | `APP_ACCOUNTS` | 格式同 `.env.example`；請用新的強密碼。只在資料庫還沒有任何帳號時使用；已搬移資料的話以搬移時設定的密碼為準 |
   | `SESSION_SECRET` | 長隨機字串（`python -c "import secrets; print(secrets.token_hex(32))"`） |
   | `OPENAI_API_KEY` | 你的 OpenAI 金鑰 |
   | `OPENAI_MODEL` | `gpt-4o-mini` |
   | `PORT` | `8765` |

4. **Health Check Path** 填 `/login`，按 **Deploy Web Service**，建置完成後開啟 `https://….onrender.com`。

注意：

- 免費網站閒置約 15 分鐘會休眠，下次開啟要等 30～60 秒喚醒；展示前先自己開一次。
- 之後 `git push` 到 `main`，GitHub Actions 的檢查全部通過後才會部署到 Render（設定方式見下方「CI/CD」），資料都在 Neon，不會遺失。
- 想用付費方案加永久磁碟也可以：不設 `DATABASE_URL`，改在 **Advanced → Add Disk** 掛在 `/app/data`。

## 從你的電腦加入 YouTube 影片

YouTube 會封鎖大部分雲端主機（包括 Render）的 IP，所以線上網站自己讀不到影片字幕。這部分改由你的電腦處理：家用網路不會被擋，讀到的內容再傳回網站，存法和網站自己讀的影片完全相同。

### 方式一：worker（建議）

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

### 方式二：一次加一部

```powershell
python tools/import_video.py "https://www.youtube.com/watch?v=..." --kb 勞基法 --site https://rag-chatbot-byg2.onrender.com
```

用你的帳號登入（從 `RAG_USERNAME`／`RAG_PASSWORD` 讀取，沒設定時會詢問，密碼輸入不顯示），加到 `--kb` 指定的資料庫。`--site` 也可以用 `RAG_SITE` 設定，省略時是本機 `http://127.0.0.1:8765`。

### 兩種方式共通

1. 先讀影片字幕（中文優先，其次英文）。有字幕就直接用。
2. 沒有字幕（或加上 `--audio`）：用 yt-dlp 下載音訊，由 **本機 Whisper**（faster-whisper，模型預設 `large-v3`）在你的 NVIDIA GPU 上轉成逐字稿，**不花錢**。每句話都有自己的時間點；中文會提示 Whisper 用繁體字和標點。RTX 4070 Ti 上 1 分鐘的影片約 6 秒轉完。
   - 沒有可用的 GPU 時自動改用 CPU（較慢）。`WHISPER_MODEL` 可換模型：`large-v3-turbo` 稍快、檔案較小（約 1.6 GB），但中文同音字錯得多（例如「橄欖球式」寫成「橄欖求是」、「身側」寫成「深側」），所以預設用 `large-v3`；`small` 更快、更不準，`WHISPER_DEVICE=cpu` 強制用 CPU。
   - 也可以加 `--engine openai`（或 `TRANSCRIBE_ENGINE=openai`）改用 OpenAI 轉錄：需要 `OPENAI_API_KEY`，依音訊長度計費，模型預設 `gpt-transcribe`（`TRANSCRIBE_MODEL` 可換），音訊切成每段 60 秒。
   - `--lang zh` 可提示語言。
3. 轉錄的音訊長度會隨逐字稿一起上傳，網站的使用量儀表板以「影片轉錄」列出：本機 Whisper 記為 US$0；OpenAI 依公開的每分鐘價格估算（見 `app/config.py` 的 `TRANSCRIBE_USD_PER_MINUTE`），實際金額以 OpenAI 帳單為準。
- yt-dlp 若顯示找不到 JavaScript 執行環境的警告，目前仍可下載；日後 YouTube 改版導致下載失敗時，依 yt-dlp 說明安裝 Deno 即可。
- 下載 YouTube 影片內容可能違反 YouTube 服務條款，請只用於你有權使用的影片。

## 檢索品質評估

```powershell
python tools/eval_retrieval.py eval/questions.json --docs eval/docs --rerank --out eval/report.md
```

- `--docs` 底下每個資料夾是一個資料庫，裡面放它的文件。這些文件會匯入一個暫時的 SQLite 資料庫，不會碰到正式資料庫。
- 題目檔每題寫出答案在哪個檔案（`expect`），必要時再寫正確段落裡的一段文字（`contains`）；`expect` 為 `null` 的題目是資料庫裡沒有答案的題目。格式見工具開頭的說明。
- 報告內容：
  - hit@1：正確段落排第一的比例。
  - hit@4：正確段落在交給 AI 的前 4 段裡的比例。
  - MRR：正確段落名次倒數的平均。
  - 0.20～0.70 各個門檻下，有答案的題目被保留幾成、沒答案的題目被擋下幾成。用來檢查門檻設得合不合理。
- 有 OpenAI 金鑰時，用和正式網站相同的混合檢索，`--rerank` 再加上 AI 重新排序，會花一點錢，報告最後會列出估計金額。`--no-ai` 只測關鍵詞檢索，免費。

### 勞基法評估結果（2026-12-21）

`eval/` 放著勞動基準法全文（全國法規資料庫，113 年 7 月 31 日修正；法律條文不受著作權保護）和 37 題評估題：

- 27 題有答案，用一般人的說法，不照抄條文。
- 7 題完全無關。
- 3 題是相近但勞基法裡沒有答案的題目，例如基本工資的金額、勞保保費。

完整報告在 [`eval/report.md`](eval/report.md)（混合檢索 + AI 重新排序，花費 US$0.025）和 [`eval/report-keyword.md`](eval/report-keyword.md)（只用關鍵詞）。

| | 只用關鍵詞 | 混合檢索 | 混合檢索 + AI 重新排序 |
|---|---|---|---|
| 正確段落排第一（hit@1） | 48% | 59% | 78% |
| 正確段落在交給 AI 的前 4 段（hit@4） | 67% | 89% | 93% |
| 門檻 0.40 保留有答案的題目 | 15% | 78% | 78% |

- **語意搜尋是必要的**：口語和法條用字差很多（「不發薪水」對「不依勞動契約給付工作報酬」），只用關鍵詞時前 4 段只找得到 67%。
- **AI 重新排序有效**：排第一的比例從 59% 提高到 78%。例如「老闆一直不發薪水，我可以馬上離職嗎？」從第 8 名排到第 1 名。
- **門檻**：無關題目的最高相關度都在 0.06 以下，有答案題目的最低是 0.32，兩者差距很大：
  - 0.40 會把 22% 有答案的題目誤判成找不到。
  - 0.30 能保留全部有答案的題目，也能擋下全部無關題目。
- **相近題目擋不下來**：例如「基本工資多少錢」相關度 0.52，比很多有答案的題目還高。這類題目要靠 AI 讀了段落後回答「找不到」，門檻沒有用。
- **限制**：只有一份文件、37 題，題目由開發者自己出。數字可以拿來比較不同做法，但不代表所有文件都是這個準確度。

## 自動化測試

```powershell
pip install -r requirements-dev.txt
python -m playwright install chromium   # 瀏覽器測試用，只要裝一次（約 150 MB）
ruff check app tests tools run.py
pytest --cov
```

- 不需要 `.env`、OpenAI 金鑰或網路：測試會用暫存的 SQLite 資料庫與兩個測試帳號，OpenAI、YouTube、天氣服務都以替身取代（`tests/fakes.py`）。
- 覆蓋率低於 80% 時 `pytest --cov` 會失敗。
- `tests/e2e` 是瀏覽器測試：用 Playwright 開真的 Chromium 操作網頁（登入、建資料庫、上傳、勾選、提問、看出處與 AI 回復標註），測的是 `static/` 的 JavaScript，API 測試碰不到這部分。網站在測試程序裡另開一個本機連接埠，用同一個暫存資料庫和 AI 替身。沒裝 Chromium 時會自動略過；CI 設了 `E2E_REQUIRED=1`，缺瀏覽器就直接失敗。只跑這部分：`pytest tests/e2e`，想看到瀏覽器畫面加 `--headed`。
- 想用 PostgreSQL 跑同一套測試：設定 `TEST_DATABASE_URL` 指向一個**空的、可以丟棄的**資料庫（每個測試前會清空所有資料表，絕對不要指向 Neon 正式資料庫）。
- 確認測試真的有效：故意把三處程式改壞（拿掉登入檢查、拿掉帳號隔離、讓「關閉 AI 備援」失效），三次都有測試失敗。
- Docker 映像的冒煙測試可在本機手動跑：`python tools/smoke_test.py http://127.0.0.1:8765`（加 `--login` 會再用 `SMOKE_USERNAME`／`SMOKE_PASSWORD` 測登入流程）。

| 檔案 | 測什麼 |
|---|---|
| `test_text.py` | 切段（500 字、重疊 100）、關鍵詞、語意分數換算、YouTube 網址、設定解析 |
| `test_accounts.py` | 密碼雜湊、登入、主帳號保護、刪除帳號連帶清除資料 |
| `test_knowledge.py` | 資料庫上限、各種檔案匯入與拒絕、混合檢索、帳號隔離、摘要、影片、匯入工具送來的逐字稿驗證 |
| `test_import_video.py` | 匯入工具與 worker：有字幕直接用、沒字幕改本機 Whisper（GPU，失敗改 CPU）或 OpenAI 轉錄、每句時間點、繁體中文提示、失敗重試、先登入再下載、用真的 ffmpeg 解碼與切音訊；worker 領工作、回報成功與失敗、網站連不到時逐步拉長等待、通行碼錯誤就停止 |
| `test_videojobs.py` | 影片佇列：被擋或沒字幕的影片排隊、各種上限與重複、worker 通行碼、同一工作只交給一個 worker、閒置時不查資料庫、卡住的工作退回或放棄、取消、刪資料庫／帳號連帶清除、本機轉錄記為 US$0 |
| `test_llm.py` | AI 回應解析、NOT_FOUND 處理、天氣工具呼叫、錯誤分類 |
| `test_qa.py` | 資料庫回答、AI 備援與標註、關閉備援的資料庫、門檻、追問改寫、語音校正 |
| `test_api.py` | 每組 API 的正常與錯誤情況、NDJSON 串流、請求編號、版本標頭 |
| `e2e/test_browser.py` | 在真的瀏覽器裡：沒登入會被導到登入頁、密碼錯誤、建資料庫並上傳、勾選後提問得到附出處的回答、找不到時改用 AI 並標註「此為 AI 回復」、上傳照片可以而其他檔案被擋、聊天室只查勾選的資料庫且重新整理後仍保留、Enter 送出與 Shift+Enter 換行、登出 |
| `test_eval_retrieval.py` | 檢索評估工具：hit@1／hit@4／MRR 的計算、門檻取捨表、只用關鍵詞與加上 AI 重新排序兩種模式、花費估算、題目檔與資料夾的錯誤 |
| `test_loginguard.py` | 打錯 5 次就暫停（連正確密碼也先擋）、期間過後解除、登入成功歸零、陌生人鎖不住你、同一來源換帳號猜也被擋、偽造 X-Forwarded-For 無效、沒有代理時不讀該標頭、記憶體有上限、新密碼至少 8 字 |
| `test_security.py` | 未登入一律 401、閒置逾時、停用即登出、管理 API 403、跨帳號一律 404、SQL 萬用字元、上傳檔不會被當成 HTML、前端不用 innerHTML、原始碼沒有金鑰、安全標頭與 CSP、頁面沒有內嵌 script／style、HTTPS cookie 設定 |

## CI/CD

每次 push 或 pull request，GitHub Actions（`.github/workflows/test.yml`）會平行執行：

| 工作 | 內容 |
|---|---|
| test (sqlite) / test (postgres) | ruff lint，再用 SQLite 與 PostgreSQL 17 各跑一次全部測試（覆蓋率下限 80%） |
| docker image smoke test | 建置 Docker 映像、啟動容器，用 `tools/smoke_test.py` 檢查登入頁、登入保護、靜態檔與登入流程；並確認不是以 root 執行、健康檢查通過 |
| security scans | gitleaks 掃描整個 git 歷史有沒有金鑰；pip-audit 檢查套件已知漏洞 |
| deploy to Render | 只在 `main` 上（push，或在 Actions 頁按 **Run workflow** 手動執行）且以上全部通過時執行：觸發 Render 部署，等到新版本上線（比對回應標頭 `X-App-Version` 是否為這次的 commit），再對線上網站跑冒煙測試 |

```
push 到 main ─┬─ 測試 · SQLite ──────┐
              ├─ 測試 · PostgreSQL ──┤
              ├─ Docker 冒煙測試 ────┼─ 全部通過 → 部署到 Render → 等新版本上線 → 線上冒煙測試
              └─ 資安掃描 ───────────┘
                 任一項失敗：GitHub 標成紅燈，不會部署，線上維持原本的版本
```

Deploy Hook 部署的是 `main` 當下最新的 commit。如果觸發前 `main` 已經有更新的 commit（例如連續合併兩個 PR），這次就略過部署，交給較新的那次執行去部署並檢查。

`X-App-Version` 取自 `APP_VERSION` 環境變數，沒設定時用 Render 自動提供的 `RENDER_GIT_COMMIT`（前 12 碼）；兩者都沒有時不送這個標頭。

另外 Dependabot（`.github/dependabot.yml`）每週檢查 Python 套件、GitHub Actions 與 Docker 基底映像的更新並開 PR。

**啟用「CI 通過才部署」（一次性設定）**：

1. Render → 你的網站 → **Settings → Build & Deploy**：把 **Auto-Deploy** 改成 **Off**（否則 push 後 Render 會不等測試就自己部署）。
2. 同一頁的 **Deploy Hook**：複製網址（這個網址等同部署權限，不要公開）。
3. GitHub → repo → **Settings → Secrets and variables → Actions → New repository secret**：名稱 `RENDER_DEPLOY_HOOK_URL`，值貼上剛才的網址。

沒有設定這個 secret 時，deploy 工作會顯示警告並略過，其他檢查照常執行。

## 測試除錯：主控台紀錄與請求編號

- **錯誤一律印在主控台（F12 → Console）**，並標示類型：`網路`（連不到伺服器，Render 免費方案可能正在喚醒）、`登入`（401）、`權限`（403）、`找不到`（404）、`輸入`（其他 4xx，例如檔名太長、名稱重複）、`伺服器`（5xx，程式錯誤）、`AI`（OpenAI 逾時、額度或金鑰問題）、`前端`（JavaScript 錯誤）。
- **詳細模式**：網址加上 `?debug=1`，或在主控台輸入 `rag.debug(true)`（`rag.debug(false)` 關閉，設定會保留）。會印出每個 API 呼叫的狀態與耗時；提問則會展開每個步驟的時間、改寫後的關鍵字，以及候選段落的相關度、門檻與 AI 評分表。
- **請求編號**：每個請求都有一個編號（例如 `req_4a9f493a`），印在主控台；伺服器錯誤時也會顯示在畫面上的錯誤訊息裡。伺服器紀錄（Render → Logs，或 `docker compose logs`）的每一行都帶著同一個編號，連同該次提問呼叫 OpenAI 的紀錄，搜尋編號即可找到伺服器端的完整原因與錯誤堆疊。
- 主控台不會印出密碼、金鑰、登入 cookie 或上傳檔案的內容。

## 冒煙測試步驟

1. 用 `.env` 中設定的帳號密碼登入。
2. 在左側輸入名稱新增資料庫（例如「勞基法」），按該資料庫的「管理」，在「📄 文件」上傳一份 TXT、MD 或 PDF（或在「🎬 影片」貼上有字幕的 YouTube 網址）。
3. 確認文件出現在管理視窗的清單中，資料庫旁的文件／影片數量也增加了。
4. 勾選「勞基法」，詢問文件中有的內容，例如「加班費怎麼算？」。畫面應該出現「📚 資料庫回答」，並附上出處。
5. 詢問文件中沒有的內容，例如「今天天氣如何？」。畫面應該出現琥珀色的 AI 回覆，下方標註「⚠ 此為 AI 回復」。需要先設定 `OPENAI_API_KEY`。

## 運作方式

1. **上傳**：系統擷取文件文字（PDF 依頁擷取），切成約 500 字、彼此重疊的段落，存進資料庫（預設為本機 SQLite `data/app.db`，可用 `DATABASE_URL` 換成其他資料庫）。每一筆資料都記錄屬於哪個帳號，查詢時只會讀取登入帳號自己的資料。
2. **檢索**（混合檢索，詳見技術文件）：
   - 追問時先請 AI 把問題改寫成完整的問題與關鍵字，原問題與改寫後的問題各搜尋一次再合併。
   - 相關度＝0.5 × 關鍵詞分數＋0.5 × 語意分數。關鍵詞分數是問題的關鍵詞（中文切成兩字一組）在段落中出現的比例；語意分數是 OpenAI 向量的餘弦相似度，把 0.20～0.60 換算成 0～1。沒有金鑰時只用關鍵詞。
   - 取前 10 段候選，請 AI 依「能不能回答問題」打 0～10 分重新排序，最好的 4 段交給 AI 回答。
3. **判斷**：
   - 最相關的段落達到門檻時，產生「資料庫回答」：
     - 有 OpenAI 金鑰時，請 AI 只根據這些段落整理回答。
     - 沒有金鑰或 AI 呼叫失敗時，直接列出段落原文。
   - 沒有段落達到門檻時，改用「AI 備援」：
     - 只把問題送給 OpenAI（不附任何文件段落），由它用一般知識回答，並標註為 AI 回復。
     - AI 呼叫逾時（30 秒）或失敗時，顯示錯誤訊息。
4. **空資料庫**：勾選的資料庫中如果沒有任何文件，會顯示提示，告知該資料庫未納入查詢。

## 專案結構

```
app/
  config.py      設定（全部從環境變數 / .env 讀取）
  accounts.py    帳號、密碼雜湊、登入
  knowledge.py   知識庫：匯入、切段、索引、檢索、刪除
  llm.py         OpenAI 連線（逾時、錯誤分類、改寫、重新排序）
  qa.py          問答流程：門檻判斷、資料庫回答 / AI 備援
  chats.py       聊天室與對話紀錄
  usage.py       OpenAI 用量統計
  youtube.py     YouTube 字幕匯入
  weather.py     天氣查詢工具
  requestlog.py  請求編號、伺服器紀錄、版本標頭
  headers.py     安全標頭（CSP、X-Frame-Options、HSTS 等）
  main.py        FastAPI：頁面、API、登入保護
static/          前端（login.html、login.js、index.html、app.js、avatar.js、app.css）
tests/           pytest 測試（OpenAI 以 fakes.py 取代）
tools/           import_video.py（從你的電腦加入 YouTube 影片，或以 --worker 處理網站上排隊的影片）、smoke_test.py（冒煙測試）、migrate_to_postgres.py
.github/         GitHub Actions（test.yml）與 Dependabot 設定
run.py           一個指令啟動
data/            執行後產生的本機資料庫（不進版本控制）
```

## 備註

- 同一個資料庫中上傳同名檔案，會更新原本的文件。新檔案被拒絕時，舊版本會保持不變。
- 完全沒有文字的 PDF（例如掃描圖片）會被拒絕。只有部分頁面沒有文字時，會告知是哪幾頁。
- 每個聊天室最多保存 90 天的紀錄；刪除資料庫時，它的聊天室與對話紀錄也會一併刪除。
- 舊版（單一帳號）的 `data/knowledge.db` 會在第一次啟動時自動搬到第一個帳號（`APP_ACCOUNTS` 的第一組），搬完後改名為 `knowledge.db.migrated`。
