FROM python:3.12-slim AS build
WORKDIR /app
COPY pyproject.toml .
COPY src ./src
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir .
FROM python:3.12-slim
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY alembic.ini .
COPY alembic ./alembic
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 dispatch
USER dispatch
CMD ["uvicorn","dispatch_engine.api:app","--host","0.0.0.0","--port","8000"]
