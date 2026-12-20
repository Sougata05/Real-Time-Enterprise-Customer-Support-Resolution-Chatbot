FROM python:3.13-slim AS builder

WORKDIR /build

RUN python -m venv /opt/venv
COPY requirements.lock.txt .
RUN /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.lock.txt

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    HOST=0.0.0.0 \
    PORT=5050 \
    SUPPORT_DB_PATH=/app/artifacts/support_chatbot.db

WORKDIR /app

RUN groupadd --system resolveai \
    && useradd --system --gid resolveai --create-home resolveai

COPY --from=builder /opt/venv /opt/venv

COPY app.py config.py ./
COPY api/ ./api/
COPY db/ ./db/
COPY ml/ ./ml/
COPY services/ ./services/
COPY data/ ./data/
COPY templates/ ./templates/
COPY static/ ./static/
COPY artifacts/models/intent_pipeline.joblib ./artifacts/models/intent_pipeline.joblib

RUN mkdir -p /app/artifacts/models /app/data \
    && chown -R resolveai:resolveai /app/artifacts /app/data

USER resolveai

EXPOSE 5050

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5050/api/v1/health', timeout=3)"]

CMD ["uvicorn", "app:application", "--host", "0.0.0.0", "--port", "5050"]
