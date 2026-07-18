FROM python:3.13-slim

WORKDIR /app

# Install deps first so the layer is cached across code changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Run as non-root; /app/data holds the SQLite fallback DB (ephemeral is fine —
# seeds regenerate at startup; use Railway Postgres for real persistence)
RUN useradd --create-home appuser && mkdir -p /app/data && chown appuser /app/data
USER appuser

EXPOSE 8000

# Railway injects PORT; default to 8000 for local docker runs
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
