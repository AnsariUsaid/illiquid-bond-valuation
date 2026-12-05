# Reproducible container: fixed Python, fixed uv, and dependencies installed
# exactly as recorded in uv.lock (--frozen fails the build if the lock is out of date).
FROM python:3.12-slim

# Same uv version used to create the lockfile.
COPY --from=ghcr.io/astral-sh/uv:0.12.9 /uv /usr/local/bin/uv

WORKDIR /app

# Use the container's Python instead of letting uv download one.
ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# Install dependencies first (cached layer), then copy the code.
COPY pyproject.toml uv.lock .python-version README.md ./
RUN uv sync --frozen --no-install-project

COPY src ./src
COPY tests ./tests
COPY data/sample ./data/sample
RUN uv sync --frozen

# The venv is already on PATH, so run directly (no re-sync at start-up).
CMD ["illiquid", "run"]
