FROM python:3.12-slim AS base
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir . && mkdir /data && chown 65534:65534 /data
USER 65534
ENV DATABASE_PATH=/data/ndr.sqlite3
EXPOSE 8080
CMD ["dellivery-ndr"]

# Optional sandbox image. BuildKit supplies only the two local ONNX model folders.
FROM node:22-slim AS speech-deps
WORKDIR /speech
RUN npm install --no-audit --no-fund --omit=dev @huggingface/transformers@3.8.1 kokoro-js@1.2.1

FROM base AS voice
USER root
RUN apt-get update && apt-get install -y --no-install-recommends espeak-ng && rm -rf /var/lib/apt/lists/*
COPY --from=speech-deps /usr/local/bin/node /usr/local/bin/node
COPY --from=speech-deps /speech /speech
COPY --from=models /whisper-small_timestamped /speech/models/onnx-community/whisper-small_timestamped
COPY --from=models /Kokoro-82M-v1.0-ONNX /speech/models/onnx-community/Kokoro-82M-v1.0-ONNX
ENV SPEECH_HOME=/speech
USER 65534

FROM base AS default
