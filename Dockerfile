# RAG 知識問答：Docker 映像
# 建置：docker compose build      啟動：docker compose up -d
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # 容器裡要接受外部連線；資料放在 /app/data（由 compose 掛到主機的 data/ 資料夾）
    HOST=0.0.0.0 \
    PORT=8765 \
    DATA_DIR=/app/data

WORKDIR /app

# 先裝套件再複製程式，改程式時不必重裝套件
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY static ./static
COPY run.py .

# 程式不用 root 執行：容器以 root 啟動，只用來把資料夾權限交給 appuser
# （Render 等平台掛上的磁碟預設屬於 root），接著立刻降為 appuser 執行程式。
# HOME 也要換成 appuser 的，否則 PostgreSQL 驅動會去讀 /root/.postgresql 而被拒絕
#（PostgreSQL 驅動 libpq 連 SSL 資料庫時，例如 Neon）
RUN useradd --uid 10001 --create-home appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app/data

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8765\")}/login', timeout=4)"

CMD ["sh", "-c", "if [ \"$(id -u)\" = 0 ]; then mkdir -p \"$DATA_DIR\" && chown -R appuser:appuser \"$DATA_DIR\" 2>/dev/null || true; HOME=/home/appuser exec setpriv --reuid=appuser --regid=appuser --init-groups python run.py; else exec python run.py; fi"]
