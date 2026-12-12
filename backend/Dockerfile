FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    JARVIS_EXECUTION_MODE=cloud

WORKDIR /app

RUN adduser --disabled-password --gecos "" --home /app appuser

COPY pyproject.toml /app/pyproject.toml
COPY src /app/src

RUN pip install --upgrade pip && \
    pip install . && \
    chown -R appuser:appuser /app

USER appuser

# Pre-download Silero VAD and LiveKit TurnDetector models into the image
RUN python -m jarvis.voice_agent download-files

CMD ["python", "-m", "jarvis.voice_agent", "start"]
