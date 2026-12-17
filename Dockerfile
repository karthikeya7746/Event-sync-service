# syntax=docker/dockerfile:1

# ---- Frontend build (Node) ------------------------------------------------
FROM node:22-alpine AS frontend-build
WORKDIR /build
# Copy only the manifests first so the npm layer is cached between code changes.
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Runs the TypeScript check, then the Vite production build (output: /build/dist).
RUN npm run build

# ---- Runtime image (Python API + compiled frontend) -----------------------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATA_DIR=/app/data \
    STATIC_DIR=/app/static
WORKDIR /app

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY --from=frontend-build /build/dist ./static

# The datasets are not baked into the image; docker-compose mounts ./data read-only.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
