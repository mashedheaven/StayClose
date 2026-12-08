# One image, two processes:
#   web:     uvicorn stayclose.main:app --host 0.0.0.0 --port $PORT   (API + PWA, single origin)
#   worker:  stayclose worker                                        (reminder scheduler)
# Run `stayclose migrate` as a release step before starting either.

FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    STAYCLOSE_ENV=production STAYCLOSE_FRONTEND_DIST=/app/frontend/dist
WORKDIR /app/backend
COPY backend/pyproject.toml ./
COPY backend/stayclose ./stayclose
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
RUN pip install --no-cache-dir . && useradd --create-home stayclose
COPY --from=web /web/dist /app/frontend/dist
USER stayclose
EXPOSE 8000
CMD ["sh", "-c", "uvicorn stayclose.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
