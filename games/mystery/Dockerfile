# Midnight Mansion service: FastAPI with a LangGraph case engine on OpenAI (or the practice model), port 8301.
# Built and run on 5 December 2026 (Docker Engine 29.10.1, Docker Desktop 4.101 on Windows 11): the image is 360 MB,
# and the service passed its health check and a smoke test inside the whole system (README.md, state table).
#
# Build context: games/mystery, plus one named context for the house plan (see compose-entry.yml). The image keeps the
# repository's layout (/srv/games/mystery, and /srv/shared/mansion/layout.json, which app/case/layout.py reads four
# folders up from itself), so the service's own path rules hold unchanged: its settings read the environment (the
# repository .env it looks for at /srv/.env is absent in the image, which pydantic-settings ignores), and the game and
# checkpoint databases go to MYSTERY_DATA_DIR, a volume.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MYSTERY_HOST=0.0.0.0 \
    MYSTERY_PORT=8301 \
    MYSTERY_DATA_DIR=/data

WORKDIR /srv/games/mystery

# The locked requirements, installed whole: requirements.txt was compiled on Windows, but it pins nothing that only
# installs there (colorama, the one package only Windows needs, installs anywhere).
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
# The house plan the case generator and validator read (shared with the web client): from the "shared" context.
COPY --from=shared mansion/layout.json /srv/shared/mansion/layout.json

# A plain user; the data folder is the only place it writes.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin mystery \
 && mkdir -p /data && chown mystery:mystery /data
USER mystery
VOLUME ["/data"]

EXPOSE 8301
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
  CMD ["python", "-c", "import os, sys, urllib.request; url = 'http://127.0.0.1:' + os.environ.get('MYSTERY_PORT', '8301') + '/health'; sys.exit(0 if urllib.request.urlopen(url, timeout=4).status == 200 else 1)"]

CMD ["python", "-m", "app"]
