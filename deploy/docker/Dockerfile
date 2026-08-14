FROM node:22-alpine AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1

WORKDIR /backend

RUN pip install --no-cache-dir uv

COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
COPY backend/agents ./agents
COPY backend/app ./app
COPY --from=frontend-builder /backend/app/static ./app/static
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./alembic.ini
COPY backend/knowledge_base ./knowledge_base
COPY backend/utils ./utils

RUN uv sync --frozen --no-dev

# 服务进程不使用 root 身份，减少容器被利用后的权限范围。
RUN groupadd --system appuser \
    && useradd --system --gid appuser --home-dir /backend appuser \
    && chown -R appuser:appuser /backend

USER appuser

EXPOSE 8000

CMD ["sh", "-c", "uv run alembic upgrade head && uv run uvicorn app.main:app --host 0.0.0.0 --port 8000"]
