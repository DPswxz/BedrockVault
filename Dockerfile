FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && test -f /usr/share/zoneinfo/Asia/Shanghai \
    && mkdir /app/data

COPY app/ app/
COPY static/ static/

EXPOSE 8765
CMD ["sh", "-ec", "test -s \"$BMT_DB_PATH\" || { echo 'BedrockVault database is unavailable' >&2; exit 1; }; exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8765 --root-path /bedrock --proxy-headers --no-access-log"]
