FROM python:3.12-slim

# Locked, reproducible install: uv resolves exactly uv.lock.
COPY --from=ghcr.io/astral-sh/uv:0.9.17 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN pip install -e ".[dev]" --no-dev --no-editable \
    && useradd --create-home railora \
    && mkdir -p /data \
    && chown railora:railora /data

USER railora
VOLUME ["/data"]
ENV PATH="/app/.venv/bin:$PATH"

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD railora --db /data/railora.db healthcheck || exit 1

ENTRYPOINT ["railora", "--db", "/data/railora.db"]
CMD ["--help"]
