# Recipe Formatter web app.
#   podman build -t recipe-formatter .
#   podman run -d -p 8000:8000 -v recipe-data:/data recipe-formatter

FROM docker.io/library/python:3.13-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first so code changes don't invalidate this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM docker.io/library/python:3.13-slim
# cairo renders PNG/JPG/PDF; Liberation Sans matches the card's text metrics.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libcairo2 fonts-liberation \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --home-dir /data app \
 && mkdir /data && chown app /data
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH \
    RF_DB=/data/recipes.db \
    PYTHONUNBUFFERED=1
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/config')"
CMD ["recipe-formatter", "serve", "--host", "0.0.0.0", "--port", "8000"]
