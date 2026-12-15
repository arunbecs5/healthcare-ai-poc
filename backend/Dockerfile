FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY backend /app
COPY sample-data /sample-data

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    SAMPLE_DATA_DIR=/sample-data \
    UPLOAD_DIR=/data/uploads \
    AUDIO_DIR=/data/audio \
    SECRET_DIR=/data/secrets

EXPOSE 8000

CMD ["python", "-m", "app.entrypoint"]
