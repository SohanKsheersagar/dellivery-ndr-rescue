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
# Rasa Tamil (CC BY 4.0). Keep model weights and hashes pinned together.
RUN pip install --no-cache-dir piper-tts==1.4.1 pathvalidate
ADD --checksum=sha256:1befd7c4034429cecf3143d5eab4810b29833420aedb951bef4092779d074d59 --chmod=644 https://huggingface.co/tinisoft/piper-ta_IN-rasa_female-medium/resolve/89e15edafc8b31e66ddf25f2adbe3bd3f20a9496/ta_IN-rasa_female-medium.onnx /speech/tamil.onnx
ADD --checksum=sha256:e49a5f947bfe64bc232d9f900a163b3b771b812780fd8efe0d411a3d8f4b4ee2 --chmod=644 https://huggingface.co/tinisoft/piper-ta_IN-rasa_female-medium/resolve/89e15edafc8b31e66ddf25f2adbe3bd3f20a9496/ta_IN-rasa_female-medium.onnx.json /speech/tamil.onnx.json
COPY --from=speech-deps /usr/local/bin/node /usr/local/bin/node
COPY --from=speech-deps /speech /speech
COPY --from=models /whisper-small_timestamped /speech/models/onnx-community/whisper-small_timestamped
COPY --from=models /Kokoro-82M-v1.0-ONNX /speech/models/onnx-community/Kokoro-82M-v1.0-ONNX
ENV SPEECH_HOME=/speech
USER 65534

FROM base AS default
