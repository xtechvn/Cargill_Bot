FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends curl \
  && rm -rf /var/lib/apt/lists/* \
  && curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:${PATH}"

COPY pyproject.toml README.md uv.lock ./
COPY src ./src
COPY sample_mcp ./sample_mcp
COPY config ./config
COPY frontend ./frontend
COPY evals ./evals
COPY docs ./docs

RUN uv sync --frozen --no-dev

ENV DATA_SOURCE=cms
ENV MCP_CONFIG_PATH=/app/config/mcp_servers.yaml
ENV SQLITE_PATH=/app/data/checkpoints.sqlite
ENV AUDIT_LOG_PATH=/app/data/audit.jsonl
ENV FLEET_SQLITE_PATH=/app/data/fleet.sqlite
ENV API_HOST=0.0.0.0
ENV API_PORT=8000

RUN mkdir -p /app/data

EXPOSE 8000

CMD ["uv", "run", "cuong-agent", "serve", "--host", "0.0.0.0", "--port", "8000"]
