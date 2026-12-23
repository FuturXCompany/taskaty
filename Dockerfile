# Taskaty container image (docs/architecture.md 12.1).
#
# Stage 1 builds the React + TypeScript frontend with Vite. Stage 2 is the
# Python runtime that serves the API and the compiled bundle from one process.

# ---- stage 1: build the frontend ----
FROM node:20-alpine AS frontend
WORKDIR /build
COPY frontend/package*.json ./
# --force: the committed lockfile lists the platform-specific esbuild and rollup
# binaries without the "optional" flag, so npm would otherwise refuse to install
# them on this platform.
RUN npm ci --no-audit --no-fund --force
COPY frontend/ ./
RUN npm run build            # -> /build/dist

# ---- stage 2: runtime ----
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000 \
    DATABASE_URL=sqlite+pysqlite:////data/taskaty.db \
    ATTACHMENT_DIR=/data/attachments
WORKDIR /app
RUN useradd --create-home --uid 10001 taskaty \
 && mkdir -p /data/attachments \
 && chown -R taskaty:taskaty /data
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/
COPY migrations/ ./migrations/
COPY alembic.ini ./
COPY --from=frontend /build/dist ./static
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh
USER taskaty
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
