# Quiz Showdown service: FastAPI with Google ADK agents (OpenAI through LiteLLM), port 8303.
# Built and run on 5 December 2026 (Docker Engine 29.10.1, Docker Desktop 4.101 on Windows 11): the image is 848 MB,
# and the service passed its health check and a smoke test inside the whole system (README.md, state table).
#
# Build context: games/quiz (see compose-entry.yml). Modelled on the other game service's Dockerfile
# (games/kitchen/Dockerfile): the same base image and the same layout. The image keeps the
# repository's layout (/srv/games/quiz), so the service's own path rules hold unchanged: its settings read the
# environment (the repository .env it looks for at /srv/.env is absent in the image, which pydantic-settings
# ignores); the games, the results outbox and the answer-key store go to QUIZ_DATA_DIR (/srv/var/quiz/data), and the
# real-call ledgers (app/agents/budget.py) to /srv/var/quiz beside it: one volume, /srv/var/quiz, keeps all of them.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LITELLM_LOCAL_MODEL_COST_MAP=True \
    QUIZ_HOST=0.0.0.0 \
    QUIZ_PORT=8303 \
    QUIZ_DATA_DIR=/srv/var/quiz/data

WORKDIR /srv/games/quiz

# requirements.txt was compiled with uv for Python 3.12 (Google ADK, LiteLLM, FastAPI, uvicorn and their pins); it
# has no Windows-only pin, so it installs as locked.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# A plain user with a home folder (the ADK and LiteLLM may write small settings or cache files there); the volume
# is the only other place it writes.
RUN useradd --create-home --uid 10003 --shell /usr/sbin/nologin quiz \
 && mkdir -p /srv/var/quiz/data && chown -R quiz:quiz /srv/var/quiz
USER quiz
VOLUME ["/srv/var/quiz"]

EXPOSE 8303
# The start period allows for the imports before the port opens: LiteLLM's alone takes about 9 s on the target PC
# (measured 5 December 2026), the ADK's a few more, and a container is slower to start than a warm local run.
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import os, sys, urllib.request; url = 'http://127.0.0.1:' + os.environ.get('QUIZ_PORT', '8303') + '/health'; sys.exit(0 if urllib.request.urlopen(url, timeout=4).status == 200 else 1)"]

CMD ["python", "-m", "app"]
