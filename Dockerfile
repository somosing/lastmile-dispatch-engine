FROM ghcr.io/astral-sh/uv:0.13.12 AS uv
FROM python:3.12-slim AS build
WORKDIR /app
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable
FROM python:3.12-slim
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY alembic.ini .
COPY alembic ./alembic
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 dispatch
USER dispatch
CMD ["uvicorn","dispatch_engine.api:app","--host","0.0.0.0","--port","8000"]
