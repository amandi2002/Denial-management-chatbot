# Backend image. NOT built or run on the development machine (Docker is not installed there);
# treat it as a starting point and build it in CI before relying on it.
# Ollama is expected to run outside this container; set OLLAMA_BASE_URL accordingly and
# ALLOW_EXTERNAL_LLM=true only when that address is a private, approved endpoint.
FROM python:3.13-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 DO_NOT_TRACK=1
WORKDIR /app
COPY requirements.txt .
RUN python -m pip install -r requirements.txt
COPY backend ./backend
COPY config ./config
COPY scripts ./scripts
COPY data/sample ./data/sample
RUN useradd --create-home --uid 10001 appuser && mkdir -p /app/data/local /app/data/raw /app/data/processed /app/data/approved \
    && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
# API_HOST=0.0.0.0 inside a container requires API_TOKEN; the app refuses to start without it.
ENV API_HOST=0.0.0.0 API_PORT=8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
