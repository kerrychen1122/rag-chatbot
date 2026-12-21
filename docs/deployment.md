# 設定與部署

[← 回到 README](../README.md)

## 環境變數

`.env`（或部署平台的環境變數）可設定：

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
- 之後 `git push` 到 `main`，GitHub Actions 的檢查全部通過後才會部署到 Render（設定方式見[開發文件的 CI/CD](development.md#cicd)），資料都在 Neon，不會遺失。
- 想用付費方案加永久磁碟也可以：不設 `DATABASE_URL`，改在 **Advanced → Add Disk** 掛在 `/app/data`。
