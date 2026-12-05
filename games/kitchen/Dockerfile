# Fridge Wars service: FastAPI with CrewAI agents on OpenAI, port 8302.
# Built and run on 5 December 2026 (Docker Engine 29.10.1, Docker Desktop 4.101 on Windows 11): the image is 1.27 GB,
# and the service passed its health check and a smoke test inside the whole system (README.md, state table).
#
# Build context: games/kitchen (see compose-entry.yml). The image keeps the repository's layout
# (/srv/games/kitchen), so the service's own path rules hold unchanged: its settings read the environment
# (the repository .env it looks for at /srv/.env is absent in the image, which pydantic-settings ignores), and
# every round, event and model-call row goes to KITCHEN_DATA_DIR, a volume.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    KITCHEN_HOST=0.0.0.0 \
    KITCHEN_PORT=8302 \
    KITCHEN_DATA_DIR=/data

WORKDIR /srv/games/kitchen

# requirements.txt was compiled on Windows; its one Windows-only pin (pywin32, for mcp and portalocker) carries the
# platform marker sys_platform == "win32", so pip skips it here by itself and the lock installs whole.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# A plain user with a home folder (CrewAI may write small settings files there); the data folder is the only
# other place it writes.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin kitchen \
 && mkdir -p /data && chown kitchen:kitchen /data
USER kitchen
VOLUME ["/data"]

EXPOSE 8302
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import os, sys, urllib.request; url = 'http://127.0.0.1:' + os.environ.get('KITCHEN_PORT', '8302') + '/health'; sys.exit(0 if urllib.request.urlopen(url, timeout=4).status == 200 else 1)"]

CMD ["python", "-m", "app"]
