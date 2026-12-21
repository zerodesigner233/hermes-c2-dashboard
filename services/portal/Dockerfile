# syntax=docker/dockerfile:1
# 构建上下文 = 仓库根：docker build -f services/portal/Dockerfile -t hermes-portal .
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/platform:/app/services/portal \
    HERMES_ENV=prod

WORKDIR /app

COPY platform/ ./platform/
COPY services/portal/ ./services/portal/

RUN pip install --no-cache-dir "fastapi>=0.115,<1" "uvicorn>=0.30,<1" "jinja2>=3.1,<4" "python-multipart>=0.0.9"

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "portal.app:app", "--host", "0.0.0.0", "--port", "8000"]
