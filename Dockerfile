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

# 不用 root 執行
RUN useradd --uid 10001 --create-home appuser \
    && mkdir -p /app/data \
    && chown -R appuser:appuser /app/data
USER appuser

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8765\")}/login', timeout=4)"

CMD ["python", "run.py"]
