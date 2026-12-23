FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY annotation_app/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY annotation_app /app/evaluation/retrieval/annotation_app
COPY datasets/retrieval_pilot_v0 /app/evaluation/retrieval/datasets/retrieval_pilot_v0
COPY worksheets/retrieval_pilot_v0 /app/evaluation/retrieval/worksheets/retrieval_pilot_v0

ENV ANNOTATION_DATASET=/app/evaluation/retrieval/datasets/retrieval_pilot_v0 \
    ANNOTATION_WORKSHEET_DIR=/app/evaluation/retrieval/worksheets/retrieval_pilot_v0 \
    ANNOTATION_DB_PATH=/data/annotations.db

VOLUME ["/data"]
EXPOSE 8090

CMD ["python", "/app/evaluation/retrieval/annotation_app/server.py", "--host", "0.0.0.0", "--port", "8090"]
