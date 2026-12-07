# The crawl fetcher (docs/crawler-fetch-broker.md): httpx and its few dependencies, the
# module, nothing else. No database driver, no configuration, no adapter code.
#
# The same base image as apps/ingestion/Dockerfile, so a relayed request goes out through the
# same Python and OpenSSL as one the worker sends itself; requirements.txt pins httpx and its
# dependencies to apps/ingestion/poetry.lock (tests/test_pins.py). Build context: apps/fetcher.
FROM python:3.12-slim

ARG REVISION=unknown
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    FETCHER_REVISION=${REVISION}

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-deps -r requirements.txt \
    && pip check \
    && groupadd --system --gid 1000 fetcher \
    && useradd --system --uid 1000 --gid fetcher --home /app fetcher
COPY makhzan_fetcher ./makhzan_fetcher

LABEL org.opencontainers.image.revision=${REVISION}
USER fetcher
ENTRYPOINT ["python", "-m", "makhzan_fetcher"]
