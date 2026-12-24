# TB TECH: one image for the API and the worker.   docker build -t tbtech .
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
# tesseract + poppler: reading photographed / scanned lab reports and PDFs. curl: health check.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr poppler-utils curl && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install -r requirements.txt
# the embedding model is part of the image, so a container starts without internet access
ENV TBSCREEN_EMBED_CACHE=/opt/embed-cache
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/embed-cache')"
COPY . .
RUN useradd -m -u 10001 app && mkdir -p /srv/data && chown -R app:app /srv /opt/embed-cache
USER app
ENV TBSCREEN_DB=/srv/data/screenings.db TBSCREEN_KB_DIR=/srv/data/kb
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=40s --retries=4 CMD curl -fsS http://127.0.0.1:8000/api/ready || exit 1
# one process per container: scale with replicas (Qdrant in embedded mode allows only one process; with QDRANT_URL set any number is fine)
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
