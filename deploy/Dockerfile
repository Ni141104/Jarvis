FROM python:3.12-slim

WORKDIR /app

COPY backend/pyproject.toml /app/backend/pyproject.toml
COPY backend/src /app/backend/src
COPY frontend/nothing-intelligence /app/frontend/nothing-intelligence
COPY deploy/start_cloud.sh /app/start_cloud.sh

RUN chmod +x /app/start_cloud.sh && \
    pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -e /app/backend

ENV PYTHONUNBUFFERED=1
ENV JARVIS_EXECUTION_MODE=cloud
EXPOSE 8000

CMD ["/app/start_cloud.sh"]
