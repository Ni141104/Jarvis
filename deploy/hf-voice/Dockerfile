FROM python:3.12-slim

WORKDIR /app

COPY backend/pyproject.toml /app/backend/pyproject.toml
COPY backend/src /app/backend/src
COPY deploy/hf-voice/start_hf_voice.sh /app/start_hf_voice.sh

RUN chmod +x /app/start_hf_voice.sh && \
    pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -e /app/backend && \
    python -m jarvis.voice_agent download-files

ENV PYTHONUNBUFFERED=1
ENV JARVIS_EXECUTION_MODE=cloud
ENV PORT=7860
EXPOSE 7860

CMD ["/app/start_hf_voice.sh"]
