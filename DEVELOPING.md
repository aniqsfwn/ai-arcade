# AI Arcade: developing

This file is for a student or collaborator who wants to run and change the code. It covers setting up, starting,
testing and stopping, the folder map, how to add a game, and the rules for collaborators. How the parts talk to
each other is in `ARCHITECTURE.md`.

Commands are given for Windows PowerShell first, then for Linux or macOS where they differ. Run them from the
repository root unless a `cd` is shown. A command marked "not verified" could not be confirmed from the files in
the repository on 5 December 2026.

## 1. What to install first

| Tool | Version | Why |
|---|---|---|
| Python | 3.11 or newer; the setup scripts ask for **3.12** by name (`py -3.12` on Windows, `python3.12` elsewhere) | The gateway and the three game services |
| Node.js | Current LTS (the web app was built on Node 26) with npm | The Nuxt 4 web app in `web/` |
| Docker | Docker Desktop or Docker Engine with `docker compose` | PostgreSQL, Redis and the Mailpit test mailbox |
| uv (optional) | Any recent version | If `uv` is on the path the setup scripts use it to make the virtual environments; otherwise they use `venv` and `pip` |
| Microsoft Edge (optional) | Current | Only for the Playwright browser tests in `web/tests/e2e` |

## 2. Setting up

1. Clone the repository and open a terminal in its root.

2. Run the setup script. It makes one virtual environment per service (`gateway/.venv`, `games/mystery/.venv`,
   `games/kitchen/.venv`, `games/quiz/.venv`), installs each service's pinned requirements, and, if there is no
   `.env` yet, writes a new one from `.env.example` with new random values for `JWT_SECRET`, `INTERNAL_SECRET` and
   `POSTGRES_PASSWORD` and with `LLM_PROVIDER=fake`.

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
   ```

   Linux or macOS:

   ```bash
   bash scripts/setup.sh
   ```

3. Install the web app's packages. The setup script does not do this.

   ```powershell
   cd web; npm ci
   ```

4. Fill in `.env` (next section).

## 3. The `.env` file

`.env` lives in the repository root. Every service reads it from there (`gateway/app/config.py` and each
`games/<game>/app/config.py`). It is never committed. `.env.example` lists the setting names with no values.

**Names that must have a value before anything starts**

| Name | What to put |
|---|---|
| `JWT_SECRET` | At least 32 random bytes. The setup script writes one into a new `.env`; to make one by hand, `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `INTERNAL_SECRET` | The same kind of value, a different one. The gateway and every game must share it. The setup script writes one into a new `.env` |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Your own choice. `docker-compose.yml` refuses to start without `POSTGRES_PASSWORD` (the setup script writes one into a new `.env`), `JWT_SECRET` and `INTERNAL_SECRET`; the user and the database name fall back to `arcade` |
| `DATABASE_URL` | `postgresql+psycopg://<user>:<password>@127.0.0.1:5433/<db>` with the three values above, or `sqlite:///var/arcade.db` to run without PostgreSQL |

**The model**

| Name | What to put |
|---|---|
| `LLM_PROVIDER` | `fake` runs every game on its practice model. It needs no key and makes no paid call. `openai` uses the real model |
| `OPENAI_API_KEY` | Only needed when `LLM_PROVIDER=openai` |
| `OPENAI_MODEL`, `OPENAI_EMBEDDING_MODEL` | The model names to use with OpenAI |
| `PRICE_INPUT_PER_M`, `PRICE_OUTPUT_PER_M` | US dollars per million tokens, used by the cost logs and `report.py` |
| `LLM_TIMEOUT_S` | Seconds to wait for one model call; the code default is 30 |

Quiz Showdown makes real calls only when `LLM_PROVIDER=openai` **and** `QUIZ_AGENTS_LIVE=true`
(`games/quiz/app/config.py`). `QUIZ_AGENTS_LIVE` is listed in `.env.example`; empty or `false` keeps the practice
models.

**Values for a local run.** These are the defaults written in the code, apart from the three marked lines.

```text
REDIS_URL=redis://127.0.0.1:6379/0
COOKIE_SECURE=false                      # not the default: plain http://localhost only
TRUSTED_PROXIES=127.0.0.1,::1
ALLOWED_ORIGINS=http://localhost:3100    # not the default
APP_BASE_URL=http://localhost:3100       # not the default; used in password-reset links
GATEWAY_HOST=127.0.0.1
GATEWAY_PORT=8300
DAILY_TOKEN_BUDGET=200000
LOG_LEVEL=INFO
SMTP_HOST=127.0.0.1
SMTP_PORT=1025
SMTP_STARTTLS=false
MYSTERY_URL=http://127.0.0.1:8301
KITCHEN_URL=http://127.0.0.1:8302
QUIZ_URL=http://127.0.0.1:8303
GATEWAY_INTERNAL_URL=http://127.0.0.1:8300
MYSTERY_HOST=127.0.0.1
MYSTERY_PORT=8301
MYSTERY_DATA_DIR=var/mystery
GAME_TOKEN_BUDGET=60000
KITCHEN_HOST=127.0.0.1
KITCHEN_PORT=8302
KITCHEN_DATA_DIR=var/kitchen
KITCHEN_JOB_TIMEOUT_S=240
KITCHEN_MAX_PARALLEL_JOBS=4
QUIZ_HOST=127.0.0.1
QUIZ_PORT=8303
QUIZ_DATA_DIR=var/quiz/data
```

- Fill in every line or delete it. The gateway's settings class has no rule that turns an empty value into the
  default, so a line such as `GATEWAY_PORT=` left empty is read as an empty string, not as 8300 (read from
  `gateway/app/config.py`; not verified by running).
- Leave `REDIS_URL` empty to keep rate-limit counters in memory. That is correct for one gateway process only.
- Leave `SMTP_HOST` empty to switch password-reset mail off. The login page then says so.
- `LOG_DIR` is optional. Empty means logs go to the console only; a folder name such as `var/logs` adds rotated
  JSON log files.
- `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` and `KITCHEN_FAKE_SCRIPT` are not needed for a local run with Mailpit.

## 4. Starting

One script starts the gateway, the three games and the web app as background processes, waits until the gateway
and the page answer, and opens the page: `powershell -ExecutionPolicy Bypass -File scripts\start.ps1` (Linux or
macOS: `bash scripts/start.sh`). It does not start PostgreSQL, Redis or Mailpit (step 1 below). `start.ps1` and
`stop.ps1` were run once on Windows on 5 December 2026: all five parts came up, the health address answered
through the page, and `stop.ps1` stopped them. The `.sh` versions have not been run.

To start the parts by hand, use this order, each in its own terminal. A game that finishes while the gateway is
down keeps the result and sends it again every 30 seconds, so the order between the gateway and the games is not
strict, but the page needs all of them.

1. PostgreSQL, Redis and Mailpit:

   ```powershell
   docker compose up -d postgres redis mailpit
   ```

   `docker-compose.yml` now describes the whole system (the page, the gateway, the three games, PostgreSQL, Redis,
   Mailpit and Caddy for HTTPS), so name these three to start only them. The whole file was built and
   run on 5 December 2026 (`docker compose build`, then `docker compose up -d` with `LLM_PROVIDER=fake`, on
   Windows 11 with Docker Desktop 4.101): all nine services came up and a smoke test through the page passed.

2. The gateway:

   ```powershell
   cd gateway; .venv\Scripts\python -m app
   ```

3. The three games:

   ```powershell
   cd games\mystery; .venv\Scripts\python -m app
   cd games\kitchen; .venv\Scripts\python -m app
   cd games\quiz;    .venv\Scripts\python -m app
   ```

4. The web app:

   ```powershell
   cd web; npm run dev
   ```

Linux or macOS: the same, with `.venv/bin/python -m app` in place of `.venv\Scripts\python -m app`, for example
`cd gateway && .venv/bin/python -m app`.

Then open <http://localhost:3100>, create an account and pick a game.

A smoke test through `http://localhost:3100`, using the paths in `arcade.json`, passed on the practice model at
about 19:02 on 5 December 2026: sign-up, sign-in, the account page, start, read and one action in each of the
three games, each leaderboard, sign-out, and each game and leaderboard page answering 200.

`scripts\start.ps1` runs the built web app when `web\.output` exists and `npm run dev` otherwise. To run the built
web app by hand instead of the development server,
`cd web; npm run build`, then `$env:PORT='3100'; $env:HOST='localhost'; node .output/server/index.mjs`.

### Addresses

| Service | Address | Quick check |
|---|---|---|
| Web app | <http://localhost:3100> | Opens the login page |
| Gateway | `http://127.0.0.1:8300` | `GET /api/health` returns `{"status": "ok"}` |
| Midnight Mansion | `http://127.0.0.1:8301` | `GET /health` |
| Fridge Wars | `http://127.0.0.1:8302` | `GET /health` |
| Quiz Showdown | `http://127.0.0.1:8303` | `GET /health` |
| PostgreSQL | `127.0.0.1:5433` (5432 inside the container) | |
| Redis | `127.0.0.1:6379` | |
| Mailpit | SMTP `127.0.0.1:1025`, inbox <http://127.0.0.1:8025> | Password-reset mails arrive here |

The browser only ever talks to the web app. The game services answer only calls that carry the internal secret,
so opening a game's address in a browser shows nothing but `/health`.

Two more development servers exist for working on one game's screen without touching the main server's build
folders. They are Nuxt layers in `web/kitchen-devserver/` (port 3101) and `web/quiz-devserver/` (port 3102); the
start command is in the comment at the top of each layer's `nuxt.config.ts`.

## 5. Testing

Run the tests of every service you touched, and the eval harness, before each pull request.

### Python services

Each service has its own `pytest.ini` and its tests in `tests/`. The tests build the service in-process with the
practice model and a temporary database, so they need no API key, no Docker and no running server. The gateway's
rate-limit tests run against in-memory counters and against a fake Redis.

```powershell
cd gateway;       .venv\Scripts\python -m pytest
cd games\mystery; .venv\Scripts\python -m pytest
cd games\kitchen; .venv\Scripts\python -m pytest
cd games\quiz;    .venv\Scripts\python -m pytest
```

Linux or macOS: `.venv/bin/python -m pytest` in each folder.

`games/quiz/tests/test_real_gateway.py` is opt-in. It runs only with `QUIZ_REAL_GATEWAY=1` set, and needs the
gateway on 8300 and the quiz service on 8303.

### Web app

`web/package.json` has no `test` script. The checks that exist are:

| Check | Command (in `web/`) | Needs |
|---|---|---|
| Type check | `npx vue-tsc --noEmit -p .` | Nothing running |
| Production build | `npm run build` | Nothing running. Run once on the evening of 5 December 2026: exit code 0 |
| Browser tests for the mystery screen and the shared pages | `npx playwright test <name>`, for example `npx playwright test mystery-case` | Every service running, the web app on 3100, Microsoft Edge |
| Browser tests for Fridge Wars | `npx playwright test -c playwright.kitchen.config.ts` | The same, plus the kitchen development server on 3101 |
| Browser tests for Quiz Showdown | `npx playwright test -c playwright.quiz.config.ts` | The same, plus the quiz development server on 3102 |

The Playwright tests open a real, visible Microsoft Edge window. Set `HEADLESS=1` to hide it. They register their
own test accounts through the page and keep them under `var/`. Getting Edge onto Linux or macOS with
`npx playwright install msedge` is not verified.

### Eval harness

```powershell
python evals/run.py --model fake
```

`evals/run.py` reads `evals/cases/<game>.json`, starts `evals/<game>_eval.py` with that game's virtual
environment, prints PASS or FAIL for each game, stores the run in `evals/results/<date>.json`, and exits with
code 0 only when every game passes. `--model fake` uses the practice models and costs nothing. `--model real`
makes paid calls.

Verified on the practice models: the command was run at about 19:00 on 5 December 2026 and every game passed
(`evals/results/2026-12-05.json`). Midnight Mansion passed 27 of 27 cases (3 repeats each), Fridge Wars 26 of 26
(3 repeats each) and Quiz Showdown 27 of 27 (3 repeats each). A case passes only if every repeat passes. The thresholds are 1.0 for every kind of case in
Midnight Mansion and Quiz Showdown, and 0.9 for normal and edge cases and 1.0 for attack cases in Fridge Wars.
Not verified: `--model real` has not been run.

### Cost report

```powershell
python report.py --runs 20 --yes
```

**This makes real, paid model calls, and with `--yes` it asks nothing first.** Without `--yes` it shows the
expected number of calls and asks "Continue? (y/n)". It runs each game's recorder,
`games/<game>/scripts/report_rows.py`, which plays one warm-up game and then the brief's scenario for that game the given number
of times (Midnight Mansion: three interrogations, one room search, one file search and one accusation; Fridge Wars: one
standard list of five ingredients), and then writes `reports/cost_report_<date>.csv`, `reports/summary.json` and
`reports/cost_report_<date>.md`. `python report.py --merge-only` makes no call and rebuilds the report from the
rows already in `reports/parts/`.

Verified: the three recorders exist and the report was made on 5 December 2026 with 20 games per game:
`reports/cost_report_2026-12-05.csv` (one row per real model call), `reports/summary.json` and
`reports/cost_report_2026-12-05.md`; the row counts and the costs are in `reports/summary.json` and in that report.
Without a recorder `report.py` skips that game and reports only rows that are already recorded.
The older per-game batch tools are `games/kitchen/scripts/cost_batch.py` and
`games/quiz/tools/batch/run_batch.py`; both make paid calls and say so at the top of the file.

`reports/` is in `.gitignore`. The hand-in report files are added on purpose with
`git add -f reports/cost_report_<date>.* reports/summary.json`.

## 6. Stopping

1. If the parts were started with the start script, run `powershell -ExecutionPolicy Bypass -File scripts\stop.ps1`
   (Linux or macOS: `bash scripts/stop.sh`). Otherwise press Ctrl+C in the terminal of the web app, each game and
   the gateway.
2. Stop the containers:

   ```powershell
   docker compose down
   ```

   This keeps the database. `docker compose down -v` also deletes the PostgreSQL volume, and every account and
   result with it.

Saved games stay in `var/mystery`, `var/kitchen` and `var/quiz`. Delete those folders to start clean.

## 7. Folder map

| Folder or file | What is in it |
|---|---|
| `gateway/` | The FastAPI gateway (it also has a `Dockerfile`, as does `web/`; both were built and run on 5 December 2026). `app/main.py` builds the app; `app/routes/` has `auth.py`, `me.py`, `games.py` (forwarding), `internal.py` (usage) and `results.py` (results and leaderboards); `app/deps.py`, `tokens.py`, `sessions.py`, `ratelimit.py`, `passwords.py`, `validation.py` hold the sign-in and limit code; `app/rules/` holds the common-password and blocked-username lists; `tests/` |
| `games/mystery/` | Midnight Mansion. `app/main.py` (routes), `app/graph.py` (the LangGraph nodes), `app/rules.py`, `app/judge.py` and `app/secret_store.py` (the killer never enters a prompt), `app/case/` (case generator and validator), `app/retrieval.py` (case files), `app/llm.py` (OpenAI and the practice model); `scripts/report_rows.py` (the cost recorder); `tests/`; `Dockerfile` (built and run on 5 December 2026) and `compose-entry.yml` (the block now in `docker-compose.yml`) |
| `games/kitchen/` | Fridge Wars. `app/main.py` (routes), `app/crew.py` (the CrewAI flow and agents), `app/jobs.py` (background jobs), `app/cleaning.py`, `app/allergens.py`, `app/safety.py`, `app/rules.py` (the checks made in code), `app/llm.py`; `scripts/` (developer checks, the cost batch and `report_rows.py`, the cost recorder); `tests/`; `Dockerfile` (built and run on 5 December 2026) and `compose-entry.yml` (the block now in `docker-compose.yml`) |
| `games/quiz/` | Quiz Showdown. `app/main.py` (routes), `app/agents/` (the Google ADK agents and their practice models), `app/flow.py` and `app/scoring.py` (rounds, timer and points in code), `app/secret_store.py` (answer keys), `app/data/bank.json` (the fixed question bank); `tools/` (developer checks and the cost batch); `scripts/report_rows.py` (the cost recorder); `tests/`; `Dockerfile` (built and run on 5 December 2026) and `compose-entry.yml` (the block now in `docker-compose.yml`) |
| `web/` | The Nuxt 4 app. `nuxt.config.ts`; `server/api/[...path].ts` (the one server route, which forwards allowed paths to the gateway); `app/pages/` (`login.vue`, `index.vue` the picker, `reset-password.vue`, `games/`); `app/composables/` (`useApi.ts`, `useSession.ts` and one per game); `app/middleware/auth.global.ts` (route guard); `app/layouts/default.vue` (header); `app/components/`; `app/game/`, `app/kitchen/`, `app/quiz/` (the 3D scenes); `public/assets/` (built 3D models and textures); `tests/e2e/` (Playwright); `scripts/` (asset builds and performance probes) |
| `shared/mansion/layout.json` | The house layout, read by `games/mystery/app/case/layout.py` |
| `art/` | Blender scripts and character definitions that produce the 3D assets (`blender/`, `characters/`, `kitchen/`, `quiz/`). Only needed when a model or character changes |
| `scripts/` | `setup.ps1` and `setup.sh` (virtual environments and `.env`), `start.ps1`, `stop.ps1`, `start.sh` and `stop.sh` (start and stop the gateway, the games and the web app), `fetch_assets.py` (downloads source art into `var/downloads/`) |
| `evals/` | `run.py`, the eval gate for all three games; `cases/<game>.json` (27, 26 and 27 cases for mystery, kitchen and quiz); `<game>_eval.py`, the runner for each game; `results/<date>.json`, the stored runs |
| `report.py` | The cost and latency report for all three games |
| `reports/` | Output of `report.py`. Ignored by git |
| `docs/` | `handin/` has one page per game (how to play, why its framework, endpoints, known gaps); `LEADERBOARD.md` is the contract between the games and the gateway for results; `ASSETS.md` and `assets-manifest.json` are the asset credits; `security/` has the two sign-in captures; `screenshots/` has eight pictures of the games |
| `var/` | Everything made at run time: databases, saved games, logs, downloads, test accounts. Ignored by git |
| `docker-compose.yml`, `Caddyfile` | The whole system for Docker Compose, with Caddy for HTTPS: built and run on 5 December 2026 on Windows with Docker Desktop, on the practice models. PostgreSQL, Redis and Mailpit are the part used in development |
| `arcade.json` | The addresses of the pages and endpoints, for an automatic checker |
| `.github/workflows/ci.yml` | The four test suites and the eval gate on the practice models, on ubuntu-latest, on every push and pull request. It ran on GitHub on the pushes of 5 December 2026 at 11:15 UTC and 12:17 UTC and both runs passed (about 5 minutes each). No branch protection is set up, so it does not block a merge |
| `.github/workflows/release.yml` | Builds the Windows and the Linux Player archive on their own systems when a version tag is pushed, and attaches them to the Release |
| `player/` | The Player build: `build.py` (assembles the folder), `launcher.py` (the window the player opens), `windows/` (`Install AI Arcade.cmd`, `AI Arcade.cmd`) and `linux/` (`install.sh`, `ai-arcade.sh`) |
| `.env.example` | Every setting name with no value |

**Making the Player build.** `player/build.py` puts a Python runtime, one packages folder per service, the four
services, the built Nuxt pages and Node.js into one folder, and refuses to finish if a private file (`.env`, a
database, a log, settings) is among the files it adds. Build the pages first, then the folder:

```
cd web; npm ci; npm run build
python player/build.py --out <folder> --zip
```

To have GitHub build both systems, push a version tag; `.github/workflows/release.yml` attaches the Windows and the
Linux archive to the Release. Settings, accounts, leaderboards and saves of a player are kept in the player's data
folder (`%LOCALAPPDATA%\AIArcade` on Windows, `~/.local/share/ai-arcade` on Linux), outside the program folder.

## 8. How to add a fourth game

The example name is `puzzle` on port 8304. The steps follow the files the three existing games use.

**1. The service, `games/puzzle/`.** Copy the shape of an existing game.

- `app/config.py`: a `Settings` class that reads the root `.env`, with `internal_secret`, `llm_provider`,
  `puzzle_host`, `puzzle_port`, `puzzle_data_dir` and `gateway_internal_url`.
- `app/__main__.py`: starts uvicorn so that `python -m app` works.
- `app/main.py` with `create_app()`. Keep the same internal contract as the other games:
  - Every route for the page is under `/games`. The gateway forwards `/api/games/puzzle/<path>` to
    `<PUZZLE_URL>/<path>` and accepts only paths that start with `games`. Path segments may hold letters, digits,
    `_` and `-` only, and the Nuxt allow-list accepts at most three segments after `games`.
  - A dependency like `internal_only()` that compares `X-Internal-Secret` with `hmac.compare_digest` and answers
    403, and a dependency like `player()` that reads `X-Player-Id` and checks it against `^AA-[0-9A-Z]{8}$`.
  - An ownership check on every game ID that answers 404 for another player's game.
  - `GET /health`.
  - `DELETE /internal/players/{player_id}`, protected by the internal secret, which deletes that player's games.
    The gateway calls it on every game when an account is deleted.
  - A results outbox: when a game ends, store the result and post it to
    `{GATEWAY_INTERNAL_URL}/internal/results` with `X-Internal-Secret`, and try again until the answer is 200, 201
    or 409 (see `_flush_results()` in any game's `main.py` and `docs/LEADERBOARD.md`).
  - After model calls, post the tokens spent to `{GATEWAY_INTERNAL_URL}/internal/usage` so the player's daily
    budget counts them (see `after_run()` in `games/mystery/app/main.py`).
  - A practice model that is used when `LLM_PROVIDER=fake`, so the tests need no key.
  - Rules that must never fail (who wins, limits, scores) in plain Python, not in a prompt.
- `requirements.in` and a compiled `requirements.txt`, `pytest.ini`, and `tests/` with a `conftest.py` that builds
  the app with the practice model.

**2. The gateway.**

- `gateway/app/config.py`: add `puzzle_url: str = "http://127.0.0.1:8304"` and add it to the `game_urls`
  property. Forwarding (`gateway/app/routes/games.py`) and the account-deletion call (`gateway/app/routes/me.py`)
  read `game_urls`, so they need no other change.
- `gateway/app/routes/internal.py`: add `"puzzle"` to the `game` field of `UsageIn`.
- `gateway/app/routes/results.py`, the leaderboard rule: add `"puzzle"` to `GAMES`; add a `PuzzleResultIn` model
  and put it in the `ResultIn` union; map its fields onto the shared columns in `_row_values()`; add its ranking
  rule to `RULES`; and check the line in `_standings()` that decides when the `used` column is added up.
- Add tests beside `gateway/tests/test_games_proxy.py` and `gateway/tests/test_results_leaderboard.py`.

**3. The web app.**

- `web/server/api/[...path].ts`: add `puzzle` to the two `ALLOWED` patterns that list the games (the `games/...`
  pattern and the `leaderboard/...` pattern). Without this the page gets 404.
- `web/app/composables/usePuzzle.ts`: the calls for the game, built on `useApi().call()` like `useQuiz.ts`.
- `web/app/pages/games/puzzle/index.vue` for the game screen and `web/app/pages/games/puzzle/leaderboard.vue` for
  its board (copy `web/app/pages/games/quiz/leaderboard.vue`, which calls `leaderboard/quiz`).
- `web/app/components/ArcadeFacade.vue`: add the game to the list the picker shows.
- The header's "Back to games" link appears on every path under `/games/` (`web/app/layouts/default.vue`), so it
  needs no change.

**4. The rest.**

- `scripts/setup.ps1` and `scripts/setup.sh`: add the service to the list so it gets a virtual environment.
- `scripts/start.ps1` and `scripts/start.sh`: add the service and its port to the list so it is started.
- `arcade.json`, `docker-compose.yml` and `.github/workflows/ci.yml`: add the game's paths, service block and test
  step.
- `.env.example`: add `PUZZLE_URL`, `PUZZLE_HOST`, `PUZZLE_PORT`, `PUZZLE_DATA_DIR`, names only.
- `docs/LEADERBOARD.md`: add the result fields the game sends.
- `evals/run.py` and `report.py`: add the game to `GAMES`, with its case file and recorder.
- `ARCHITECTURE.md` and this file: add the port, the endpoints and the start command.

## 9. Rules for collaborators

**How to join.** Fork the repository and open a pull request, or ask to be added as a collaborator.

- Work on a branch. Never push straight to `main`.
- Before each pull request, run the tests of every service you changed (section 5) and the eval harness
  (`python evals/run.py --model fake`). Both use the practice model and cost nothing.
- Never commit `.env`. It is in `.gitignore`; keep it there. If you add a setting, add its name with no value to
  `.env.example`.
- Never put a key, a password or a secret in code, a test, a log line or a document. A key that was committed
  must be revoked, not only deleted.
- Do not commit virtual environments, `node_modules`, databases, logs or anything under `var/`.
- Keep one virtual environment per service. Do not install one game's framework into another service.
- Keep the rules that must never fail in plain Python (who is guilty, the allergy check, the scores, the limits).
  The model writes words; code decides outcomes.
- A real-model batch costs money. Say how many calls you expect before you run `report.py` or
  `evals/run.py --model real`.
- When you change a shared file (`gateway/`, `web/nuxt.config.ts`, `web/server/api/[...path].ts`,
  `web/package.json`, `docker-compose.yml`, `.env.example`), keep the change small and say so in the pull request.

## 10. Not built

- The start and stop scripts for Linux and macOS (`scripts/start.sh`, `scripts/stop.sh`) are written but have not
  been run. The Windows ones were run once (section 4).
- `docker-compose.yml` describes the whole system, and `gateway/`, `web/`, `games/mystery/`, `games/kitchen/` and
  `games/quiz/` have a `Dockerfile` each. All of it was built and run on 5 December 2026, but only on one Windows 11
  machine with Docker Desktop 4.101 and only on the practice models; it has not been run on Linux or macOS.
- HTTPS was run on 5 December 2026 with a certificate from Caddy's own local authority (a `Caddyfile` and a `caddy`
  service in `docker-compose.yml`), so a browser warns until that authority is trusted. The HTTP and HTTPS
  captures are `tcpdump` text files, not Wireshark screenshots (`SECURITY.md`, section 2).
- The web app has no unit tests and no `npm test` script; it has a type check, a build and Playwright browser
  tests.
- The eval harness has been run on the practice models only; `python evals/run.py --model real` has not been run
  (see section 5).
- The continuous-integration workflow (`.github/workflows/ci.yml`) runs on every push and pull request; both runs on
  5 December 2026 passed. No branch protection is set up, so a failing run does not block a merge.
- The Player build exists (`player/`, section 7). Tested on 5 December 2026 on Windows only: the folder made by
  `player/build.py` started all five parts on the practice model from its own bundled Python and Node.js and passed
  the smoke test. Not tested: a machine with no Python or Node.js installed, the "Install AI Arcade.cmd" script, the
  "Test key" button with a real key, sending real mail, and the Linux build (the release workflow makes it; whether
  that run succeeded is on the Releases page).
