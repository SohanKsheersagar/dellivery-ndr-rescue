FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir . && mkdir /data && chown 65534:65534 /data
USER 65534
ENV DATABASE_PATH=/data/ndr.sqlite3
EXPOSE 8080
CMD ["dellivery-ndr"]
