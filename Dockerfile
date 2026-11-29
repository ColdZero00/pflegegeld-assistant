# gehört: one container = API + built website. The privacy filter model (2.7 GB) is downloaded
# on first start into the /data volume, so the image stays small and redeploys stay fast.
FROM node:22-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY shared/ /app/shared/
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# git: the privacy filter package is installed straight from its GitHub repository.
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt backend/requirements-privacy.txt backend/
# CPU-only PyTorch: the GPU build would add ~2 GB that a Fly machine cannot use.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r backend/requirements.txt -r backend/requirements-privacy.txt huggingface_hub
COPY . .
COPY --from=web /app/frontend/dist frontend/dist
ENV AI_PROFILE=api \
    PRIVACY_FILTER_CHECKPOINT=/data/privacy-filter/original \
    PRIVACY_FILTER_DEVICE=cpu \
    FAST_LLM_MODEL="" \
    SESSION_LOG=false
EXPOSE 8080
# With PRIVACY_FILTER=nearai or patterns there is no local model to download (and no volume needed).
CMD ["sh", "-c", "[ \"${PRIVACY_FILTER:-opf}\" != opf ] || [ -f /data/privacy-filter/original/config.json ] || python scripts/setup_privacy_filter.py --directory /data/privacy-filter; cd backend && exec uvicorn app.main:app --host 0.0.0.0 --port 8080 --no-access-log"]
