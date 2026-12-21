# 開發、測試與 CI/CD

[← 回到 README](../README.md)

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
