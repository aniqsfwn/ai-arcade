# AI Arcade gateway: FastAPI service for accounts, sessions, rate limits and forwarding to the three games, port 8300.
# Built and run on 5 December 2026 (Docker Engine 29.10.1, Docker Desktop 4.101 on Windows 11): the image is 293 MB,
# and the service passed its health check and a smoke test inside the whole system (README.md, state table).
#
# Build context: gateway (see docker-compose.yml). The image keeps the repository's layout (/srv/gateway), so the
# service's own path rules hold unchanged: its settings read the environment (the repository .env it looks for at
# /srv/.env is absent in the image, which pydantic-settings ignores), and the account-rule lists it reads at start
# (app/rules/*.txt) are inside app/. Inside Compose the gateway keeps its data in PostgreSQL and its rate-limit
# counters in Redis, and logs to the console, so it writes nothing to its own disk and needs no volume.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    GATEWAY_HOST=0.0.0.0 \
    GATEWAY_PORT=8300

WORKDIR /srv/gateway

# requirements.txt was compiled with uv for Python 3.12 and has no Windows-only pin, so it installs as locked.
# (uvloop is not in the lock because it was compiled on Windows; uvicorn then uses the standard asyncio loop.)
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# A plain user with no shell; the service writes no files.
RUN useradd --create-home --uid 10000 --shell /usr/sbin/nologin gateway
USER gateway

EXPOSE 8300
HEALTHCHECK --interval=10s --timeout=5s --start-period=20s --retries=5 \
  CMD ["python", "-c", "import os, sys, urllib.request; url = 'http://127.0.0.1:' + os.environ.get('GATEWAY_PORT', '8300') + '/api/health'; sys.exit(0 if urllib.request.urlopen(url, timeout=4).status == 200 else 1)"]

# The same start as a local run: `python -m app` from the gateway folder (app/__main__.py).
CMD ["python", "-m", "app"]
