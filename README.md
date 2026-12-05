# AI Arcade

Three AI games behind one sign-in, played from one Nuxt 4 page. Each game is built on a different agent framework,
and in each one the rules that must never fail (who wins, what is allowed, limits and scores) are plain Python: the
model writes the words, the code decides.

| Game | What you do | Framework | Folder |
|---|---|---|---|
| **Midnight Mansion** | Question the household of a Victorian mansion, search its rooms, and name the killer | LangChain and LangGraph | `games/mystery/` |
| **Fridge Wars** | Pick what is in your fridge, declare your allergies, and watch a kitchen crew cook and judge a dish | CrewAI | `games/kitchen/` |
| **Quiz Showdown** | Play a five-round quiz show against AI contestants with a host | Google ADK (on OpenAI, through LiteLLM) | `games/quiz/` |


One gateway (`gateway/`, FastAPI) holds the accounts, the sign-in cookie, the rate limits and the leaderboards, and
is the only door to the games. The page (`web/`, Nuxt 4 with Babylon.js scenes) talks only to the gateway.

## Screenshots

![Midnight Mansion: questioning a suspect](docs/screenshots/midnight-mansion-questioning.png)
*Midnight Mansion: questioning a suspect.*

![Midnight Mansion: the verdict](docs/screenshots/midnight-mansion-verdict.png)
*Midnight Mansion: the verdict.*

![Fridge Wars: picking what is in the fridge](docs/screenshots/fridge-wars-picking.png)
*Fridge Wars: picking what is in the fridge.*

![Fridge Wars: the kitchen crew cooking](docs/screenshots/fridge-wars-cooking.png)
*Fridge Wars: the kitchen crew cooking.*

![Fridge Wars: the verdict on the dish](docs/screenshots/fridge-wars-verdict.png)
*Fridge Wars: the verdict on the dish.*

![Quiz Showdown: a question on screen](docs/screenshots/quiz-showdown-question.png)
*Quiz Showdown: a question on screen.*

![Quiz Showdown: the answer revealed](docs/screenshots/quiz-showdown-reveal.png)
*Quiz Showdown: the answer revealed.*

![Quiz Showdown: the final scoreboard](docs/screenshots/quiz-showdown-final.png)
*Quiz Showdown: the final scoreboard.*

## Play it (Player build)

For someone who only wants to play. Nothing needs installing first: no Python, no Node.js, no Docker, no terminal.

1. **Download.** On this repository's **Releases** page, take `AIArcade-windows.zip` (Windows) or
   `AIArcade-linux.tar.gz` (Linux).
2. **Install.** Windows: unzip it and double-click **Install AI Arcade**. Linux: unpack it and run `sh install.sh`.
   The game is copied to your own programs folder and "AI Arcade" appears in the Start menu (or the applications
   menu). No administrator rights are needed.
3. **First run.** Open **AI Arcade**. A small window asks for:
   - your **OpenAI API key** (required for the real model), with a **Test key** button that tells you at once
     whether the provider accepts it;
   - optionally, an **email address and its app password**, which makes "Forgot password" send real mail. Leave
     them empty and the sign-in page says "Password reset is off".

   You can also press **Play on the practice model (no key)**: every game then runs on its built-in practice model
   and costs nothing.
4. **Play.** A browser tab opens at **http://localhost:3100**. Create an account, pick a game, play. Each game has
   a "Leaderboard" link.
5. **Stop.** Keep the AI Arcade window open while you play. Closing it stops the games.

Where your things are kept: `%LOCALAPPDATA%\AIArcade` on Windows, `~/.local/share/ai-arcade` on Linux. That folder
holds `settings.json` (your key and email settings; they are saved nowhere else, and never in the installer or this
repository), your accounts and leaderboards (an SQLite file) and each game's saves. It is outside the program
folder, so installing a newer version keeps everything. To change the key later, open "AI Arcade settings"
(Windows) or run `ai-arcade.sh --setup` (Linux).

The Player build runs one gateway process, so its rate-limit counters are kept in memory; the Developer build uses
Redis. Everything listens on `127.0.0.1` only: nothing is reachable from the network.

How it is made: `player/build.py` puts a Python runtime, one packages folder per service, the four services, the
built Nuxt pages and Node.js into one folder; `player/launcher.py` is the window you open. The Windows build was
made and tested on Windows on 5 December 2026 (it started all five parts on the practice model and passed the same
sign-up, sign-in, game and leaderboard checks as the Developer build). The Linux build is made by the release
workflow (`.github/workflows/release.yml`) when a version tag is pushed.

## State of this hand-in (5 December 2026)

Read this first; it says what works and what does not.

| Part | State |
|---|---|
| Three games, playable in the page on the practice model and on the real model | Built. Midnight Mansion has two playable rooms (library and study) joined by a small hall, and three of a case's five suspects can be met in 3D; the larger mansion in its design is not built (`docs/handin/mystery.md`, "Known gaps") |
| Accounts: sign-up, sign-in, forgot password, JWT in an HttpOnly cookie, server-side rate limits | Built and tested (`gateway/tests`) |
| A leaderboard for each game | Built in the gateway; a page for each game |
| Cost and latency report from real games | `reports/` (see "What a game costs" below) |
| Evaluation harness | `python evals/run.py --model fake`; cases in `evals/cases/` |
| Player build | On the Releases page for Windows and Linux; both archives there are built by the release workflow, each on its own system. The same Windows build was also made on the build machine and tested there on the practice model: the install script copied the program and made its two Start-menu entries, the folder started all five parts from its own Python and Node.js, sign-up, sign-in, each game and each leaderboard worked, and a whole Quiz Showdown game was played in a browser against it. Linux: built by the release workflow on Linux; not played by hand. Not tried: a computer with no developer tools installed, the "Test key" button with a real key, and sending real mail |
| **`docker-compose.yml` for the whole system** | **Built and run on 5 December 2026** on Windows 11 with Docker Desktop 4.101 (Docker Engine 29.10.1, Docker Compose v5.8.1, WSL 2 with 4 GB of memory). `docker compose build` built all five images (gateway 293 MB, mystery 360 MB, quiz 848 MB, kitchen 1.27 GB, web 469 MB). `docker compose up -d` with `LLM_PROVIDER=fake` brought up all nine services and every health check passed (Caddy has none). A smoke test through http://localhost:3100 on the paths in `arcade.json` passed: health, sign-up, sign-in, the account page, start, read and one action in each game, each leaderboard, sign-out, and each game page and leaderboard page. A second start from a newly generated `.env` under another project name (`docker compose up -d --build`) passed the same tests. Still missing: it was run on the practice models only and on this one Windows machine, and `scripts/setup.sh` and `scripts/start.sh` have not been run on Linux or macOS. The same evening the repository was cloned fresh from GitHub into an empty folder, given a `.env` made the way the setup script makes it, and started with one `docker compose up -d --build`: all nine services came up healthy and the same sign-up, sign-in, game, leaderboard, rate-limit and reset-mail checks passed |
| HTTPS (Caddy in front of the page) and the HTTP against HTTPS capture | Run on 5 December 2026. Caddy 2.11.9 answered 200 on `https://localhost:3443` with `Strict-Transport-Security: max-age=31536000`, and `http://localhost:3080` answered 301 to it. A sign-in was captured with `tcpdump` over HTTP (email and password readable) and over HTTPS (only a TLS handshake and encrypted records); the captures are the text files `docs/security/signin-over-http.txt` and `signin-over-https.txt`, not Wireshark screenshots (`SECURITY.md`, section 2). Still missing: the certificate is from Caddy's own local authority, so a browser warns until that authority is trusted, and the checks used a client that skips certificate verification; TLS ends at Caddy, and the hop from Caddy to the page inside Docker's private network is plain HTTP |
| Email verification or an authenticator-app second step (optional in the brief) | Neither is built |

## Run it from the code (Developer build)

For a student or collaborator. You need Python 3.12 (3.11 or newer works),
Node.js (current LTS) and, for PostgreSQL and Redis, Docker. Without Docker the gateway also runs on a SQLite file
with in-memory rate-limit counters (correct for one gateway process only).

Windows PowerShell, from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # virtual environments, and a .env with new random secrets
cd web; npm ci; cd ..
```

Linux or macOS: `bash scripts/setup.sh`, then `cd web && npm ci`.

The setup script writes `LLM_PROVIDER=fake` into the new `.env`: every game then runs on its practice model, needs no
key and costs nothing. For the real model set `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_MODEL` and the two
prices (`PRICE_INPUT_PER_M`, `PRICE_OUTPUT_PER_M`) in `.env`; Quiz Showdown also needs `QUIZ_AGENTS_LIVE=true`.
The key stays on the server: it is never sent to the browser.

Then start everything with one script. It starts the gateway, the three games and the page, waits until they
answer, and opens **http://localhost:3100** in the browser:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1    # stop again with scripts\stop.ps1
```

Linux or macOS: `bash scripts/start.sh`, and `bash scripts/stop.sh` to stop. The same parts can be started one by
one, each in its own terminal; the commands are in `DEVELOPING.md`, section 4, "Starting".

Sign up with an email, a username and a password, pick a game, and play. Each game has a "leaderboard" link.

With Docker, the one-command start is `docker compose up --build`; it needs a `.env` with `POSTGRES_PASSWORD`,
`JWT_SECRET` and `INTERNAL_SECRET` set (see the state table: built and run on 5 December 2026 on Windows with
Docker Desktop, on the practice models).

## The three games

How each game is played, why its framework was chosen, and what its harness guarantees are in `HARNESS.md`.

**Ranking rules** (each board shows only its own game; a score can only arrive from the game service, never from
the page):

| Game | Rule | Why |
|---|---|---|
| Midnight Mansion | Most cases solved, then fewest questions used on solved cases | Solving is the point; asking fewer questions is the skill |
| Fridge Wars | Highest total of critic scores for served dishes, then fewest redos on served dishes | A refused dish scores nothing; needing fewer tries is better cooking |
| Quiz Showdown | Most total points across finished games, then most games finished | Points reward accuracy, and playing more shows breaks a tie |

Last tie-breaks for every game: who reached the total first, then the username. The rule text each board shows comes from the gateway (`gateway/app/routes/results.py`) and is shown on the board.

## What a game costs

From `reports/cost_report_2026-12-05.md`, computed by `report.py` from one row per real model call:

<!-- cost-table -->
| Game | Fixed scenario | Real games counted | Model calls per game | Cost per game (average) | Most expensive game | Per 1,000 games | Whole game, average | Errors |
|---|---|---|---|---|---|---|---|---|
| Midnight Mansion | 3 questions, 1 room search, 1 file search, 1 accusation | 20 | 5 | $0.00026 | $0.00038 | $0.26 | 4.9 s | 0.0% of calls |
| Fridge Wars | one standard list of five ingredients | 20 | 9.45 | $0.00377 | $0.00437 | $3.77 | 43.0 s | 0.0% of calls |
| Quiz Showdown | 5 rounds, one or two AI contestants (a fixed plan of 20 games) | 20 | 22.15 | $0.00193 | $0.00247 | $1.93 | 7.3 s | 0.0% of calls |

One game of each costs about $0.0060 on `gpt-6-luna` at $0.1 per million input tokens and $0.5 per million output tokens: about $5.96 for 1,000 players who play all three once. The report made 732 real model calls and cost $0.1193 in all. A Quiz Showdown game started from the page has three AI contestants and costs a little more than its row shows (see the report).
<!-- /cost-table -->

Run it yourself with `python report.py --runs 20 --yes` (this makes real, paid calls; without `--yes` it shows the
expected number of calls and asks first).

## Troubleshooting

| What you see | What to do |
|---|---|
| The page loads but sign-in fails with a network error | The gateway is not running on port 8300, or `.env` lacks `JWT_SECRET` or `INTERNAL_SECRET`. Run the setup script again on a machine with no `.env`, or fill them in |
| "Too many requests" with a wait time | That is the server-side rate limit (status 429 with `Retry-After`). Wait for the time shown |
| A game says the model is not available | `LLM_PROVIDER=openai` is set without a working `OPENAI_API_KEY` or `OPENAI_MODEL`. Set `LLM_PROVIDER=fake` to play on the practice model |
| "Password reset is off", or no reset mail arrives | Mail goes to the local test mailbox (Mailpit, http://127.0.0.1:8025) when Docker is running; without a mail server there is no reset mail |
| The 3D scene is slow to appear the first time | The scenes compile their shaders on first load; later loads are quick |
| Sign-up or sign-in answers "Something went wrong" | `.env` names a Redis or PostgreSQL server that is not running. Start them (`docker compose up -d postgres redis mailpit`), or run without Docker: `DATABASE_URL=sqlite:///var/arcade.db` and an empty `REDIS_URL` |
| The gateway stops at start with a message about a setting | An empty line such as `GATEWAY_PORT=` in `.env` overrides the default with nothing. Delete the line or give it a value |

## Rate-limit counters

The developer build keeps rate-limit counters in Redis (`REDIS_URL`), shared by every gateway worker. With
`REDIS_URL` empty the gateway falls back to in-memory counters, which are correct for **one process only**.

## Where to read more

| File | What is in it |
|---|---|
| `DEVELOPING.md` | Setting up, starting, testing and stopping; the folder map; adding a game; rules for collaborators |
| `ARCHITECTURE.md` | The diagram, the path of one click from the browser to the model and back, every endpoint |
| `docs/handin/` | One page per game: how to play, why its framework, its endpoints, known gaps |
| `HARNESS.md` | For each game: what the model never sees, what the code decides, failure handling, and one attack before and after |
| `SECURITY.md` | Passwords, tokens, cookies, rate limits, what responses may carry, HTTPS, and what was not done |
| `PRODUCTION.md` | What would be monitored, alerted on, logged and never logged with real players |
| `arcade.json` | The addresses of the pages and endpoints, for an automatic checker |
