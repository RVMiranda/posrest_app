FROM python:3.13-slim-bookworm

ARG REQUIREMENTS_FILE=requirements/prod.txt

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=America/Mexico_City \
    RUFF_CACHE_DIR=/tmp/.ruff_cache

WORKDIR /app
COPY requirements/ /app/requirements/
RUN pip install --no-cache-dir -r "${REQUIREMENTS_FILE}" \
    && useradd --create-home posrest

COPY --chown=posrest:posrest pyproject.toml /app/pyproject.toml
COPY --chown=posrest:posrest backend/ /app/backend/
WORKDIR /app/backend
USER posrest
