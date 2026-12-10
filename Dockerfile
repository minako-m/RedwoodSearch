# One image for production: the built website plus the API that serves it (api/website.py), so the
# page and /api share one address. Config comes from environment variables (see .env.example).

# 1. Build the website into web/dist.
FROM node:24-slim AS web
RUN npm install -g pnpm@12.14.0
WORKDIR /web
COPY web/package.json web/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm build

# 2. The API, with only the runtime Python packages.
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.22 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY api/ api/
COPY core/ core/
COPY db/ db/
COPY ingest/ ingest/
COPY --from=web /web/dist web/dist

# Apply any new migrations, then start one API process: the AI rate limit is kept in memory, so
# there must be exactly one.
CMD ["sh", "-c", ".venv/bin/python -m db.migrate && exec .venv/bin/uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
