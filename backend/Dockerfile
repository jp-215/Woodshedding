FROM python:3.13-slim

WORKDIR /app

# Install deps first so the layer is cached across code changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Run as non-root
RUN useradd --create-home appuser
USER appuser

EXPOSE 8000

# Railway injects PORT; default to 8000 for local docker runs
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
