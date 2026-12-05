# PRODUCTION.md

AI Arcade: what to add before real players (brief section 9). Each row says what the code does today, with the
file that shows it, and what would be added. "Not built" means the repository has no code for it on
5 December 2026. Alert thresholds are proposals, not measurements.

## Summary: monitor, alert on, log, never log

| Question | Answer | Built today |
|---|---|---|
| Monitor | p50 and p95 latency per model call and per game; tokens and cost per game; error, timeout and retry rate per game and model; 429 replies per limit; rejected inputs and failed safety checks; log lines per level; health of the four services | The numbers are in the logs and in each game's call table. No dashboard |
| Alert on | p95 latency over target; error rate up; daily cost over limit; a jump in `ERROR` lines or in `rate_limited`, `internal_auth_failed`, `refresh_reuse_detected` or `allergy_check_failed` events; a failed health check | Not built. The events are logged; nothing watches them |
| Log | One JSON object per line from every service: time, service, level, request ID, player ID, game, game ID, step, event, model, tokens, latency, cost, outcome | Built in all four services; the quiz service does not log tokens or cost |
| Never log | Passwords, session tokens, API keys, emails, the internal secret, the killer, quiz answer keys, questions, replies, full prompts | Built: every logger writes only allow-listed fields, and tests check it |

## 9.1 Evaluation in production

| Item (brief 9.1) | In the project today | Added in production |
|---|---|---|
| Run the eval harness in CI on every change | `evals/run.py` exists and exits 0 only when every game meets its thresholds. It was run on the practice models at about 19:00 on 5 December 2026 and every game passed: 27, 26 and 27 cases for mystery, kitchen and quiz (`evals/cases/`, result in `evals/results/2026-12-05.json`); the real-model mode has not been run. A workflow that runs the four test suites and `python evals/run.py --model fake` on every push and pull request is in `.github/workflows/ci.yml`; it ran on GitHub on 5 December 2026 at 11:15 UTC and 12:17 UTC and both runs passed | A branch rule that makes the workflow a required check that blocks the merge on failure |
| Safety cases are release blockers | The safety rules are tests: `gateway/tests/test_privacy.py`, `games/mystery/tests/test_secrets.py`, `games/kitchen/tests/test_safety.py`, `games/quiz/tests/test_key_isolation.py`. The CI workflow runs them on every push and pull request (both runs on 5 December 2026 passed), but no branch rule makes it block a merge | These files and the `attack` eval cases become required checks; no release tag while one fails |
| Re-run evals when the model version changes | The model is one setting, `OPENAI_MODEL` (`.env.example`), written on every `model_call` log line (`games/mystery/app/main.py:211-216`). No automatic re-run | A weekly run of `python evals/run.py --model real`, and a required run when `OPENAI_MODEL` or a prompt file changes |
| Sample live games for review | Not built. The data exists: each game's history and model calls in `games/mystery/app/store.py` and `games/kitchen/app/store.py` | A weekly script that picks 20 finished games per game at random; every bad one becomes a case in `evals/cases/` |
| Optional: player feedback | Not built | A thumbs up or down per finished game, stored with the game ID and request ID |

## 9.2 Latency and cost in production

| Item (brief 9.2) | In the project today | Added in production |
|---|---|---|
| Record latency, tokens and cost for every model call | Mystery and Kitchen store one row per call and write one `model_call` log line with model, tokens, latency and cost (`games/mystery/app/main.py:204-216`, `games/mystery/app/store.py:73`, `games/kitchen/app/llm.py`, `games/kitchen/app/jobs.py`). Quiz writes each real call to a ledger file, not to the log (`games/quiz/app/agents/models.py`, `games/quiz/app/agents/budget.py`). Token counts come from the provider's reply; prices from `PRICE_INPUT_PER_M` and `PRICE_OUTPUT_PER_M` | Quiz writes the same log line; all lines go to one log store |
| Dashboard: p50 and p95 latency, cost per game, error rate, per game and per model | Not built. `report.py` computes these offline from recorded rows | Grafana on the log store, one panel per figure, split by `game` and `model` |
| Budgets: per game, per player per day, per month | Per game: Mystery stops calling the model after 60,000 tokens or the question budget (`games/mystery/app/config.py:30`, `games/mystery/app/graph.py:156`); Kitchen allows two redos, one active round per player and 240 seconds per round (`games/kitchen/app/rules.py:13`, `games/kitchen/app/config.py`); Quiz has fixed rounds, two replacement questions per round and a fixed spending limit of 40 real calls or $0.05 in total, enforced in code (`games/quiz/app/agents/pipeline.py`, `games/quiz/app/agents/budget.py`). Per player per day: 200,000 tokens, refused with 429 and `Retry-After` (`gateway/app/config.py:51`, `gateway/app/routes/games.py:42-48`); all three games report their tokens to `/internal/usage`, Quiz once per game when its preparation ends (`report_usage` in `games/quiz/app/main.py`). Per month: not built | A monthly total that switches the games to the practice model when reached; a spending limit on the provider account |
| Alerts: p95 over target, error rate up, daily cost over limit | Not built | p95 model-call latency over 15 seconds for 10 minutes; `error` or `timeout` on more than 5% of model calls in 15 minutes; the day's summed `cost` over the limit |
| Timeouts and retries with a cap | Model call timeout `LLM_TIMEOUT_S`, default 30 seconds (`games/*/app/config.py`). The library's own retries are off for chat calls; Mystery and Kitchen retry once in code (`games/mystery/app/llm.py:71-73`, `games/mystery/app/graph.py:203-222`, `games/kitchen/app/llm.py`). Kitchen fails a round after 240 seconds (`games/kitchen/app/jobs.py`). Quiz asks a contestant at most twice and takes a failed round from the question bank (`games/quiz/app/agents/pipeline.py`). Gateway to game: 60 seconds, then 504, 503 or 502 with a plain message (`gateway/app/config.py:63`, `gateway/app/routes/games.py:71-84`) | A circuit breaker per game: after five failed model calls in a row, answer "busy" at once for one minute |
| Re-run the 20-game report after every model or prompt change | `report.py` exists (`python report.py --runs 20 --yes`) and was run on 5 December 2026 with 20 games per game: `reports/cost_report_2026-12-05.csv` (one row per real model call), `reports/summary.json` and `reports/cost_report_2026-12-05.md` (the row counts and costs are in those two files). Nothing re-runs it automatically | The release checklist requires a new `reports/cost_report_<date>` when the model or a prompt changes |

## 9.3 Logs

All four services write one JSON object per line (`gateway/app/logs.py`, `games/mystery/app/logs.py`,
`games/kitchen/app/logs.py`, `games/quiz/app/logs.py`).

| Field (brief 9.3) | Example in our logs | In the project today | Added in production |
|---|---|---|---|
| Time, service, level | `2026-12-05T10:15:02.123456Z`, `kitchen`, `INFO` | On every line in all four services (`JsonFormatter` in each `logs.py`) | Nothing |
| Request ID (same in every service for one click) | `req_` plus 16 hex characters | Made by the Nuxt server (`web/server/api/[...path].ts:31`), kept by the gateway when it comes from a trusted proxy (`gateway/app/main.py:81-84`), forwarded to the game (`gateway/app/routes/games.py:66`), used by the game (`games/mystery/app/main.py:128-129`) | Shown to the player on error pages |
| Player ID (the Game ID, never the email) | `AA-` plus 8 characters | On every line (`gateway/app/sessions.py:14-18`, `gateway/app/deps.py:67-70`). The email is not a log field | Nothing |
| Game and game ID | `mystery`, a 16-character ID | `game` on every game-service line, `game_id` on game events; the gateway logs `game` on forwarding errors (`gateway/app/routes/games.py:74-83`) | `game` on every forwarded request line in the gateway |
| Step and event | `interrogate`, `allergy_check_failed` | `event` on every line; `step` on model calls in Mystery and Kitchen; Quiz has `round` and `kind`, no `step` (`games/quiz/app/logs.py`) | `step` in Quiz |
| Model, input tokens, output tokens, latency ms, cost | Fields `model`, `input_tokens`, `output_tokens`, `latency_ms`, `cost` | On each `model_call` line in Mystery and Kitchen (`games/mystery/app/main.py:211-216`, `games/kitchen/app/jobs.py`). Not in the Quiz log | The same five fields in Quiz |
| Outcome | `ok`, `rejected`, `timeout`, `error`, `retry` | Field `outcome` (`gateway/app/deps.py:33-34`, `gateway/app/routes/games.py:74`, `games/kitchen/app/crew.py`) | Nothing |

| Rule (brief 9.3) | In the project today | Added in production |
|---|---|---|
| Never log passwords, session tokens, API keys, the secret answer, or full prompts | Each formatter writes only allow-listed fields (`gateway/app/logs.py:21-27,40-43`, same in each game). Tests read the log and find no password, email, token or secret (`gateway/tests/test_privacy.py:62,91`), no question or reply (`games/mystery/tests/test_secrets.py:98`), no quiz key (`games/quiz/tests/test_key_isolation.py:153`). Paths are logged without the query string (`gateway/app/main.py:106-109`) | A CI check that fails when an allow-list gains a field without review |
| Keep full prompts and replies in a trace tool, short retention, developers only | Not built for full prompts and replies, which are not kept. Each game keeps its own history per game in a SQLite store, and each game has a trace command that reads it without prompts or secrets (`games/mystery/scripts/trace.py <game_id>`, `games/kitchen/scripts/trace.py <round_id>`, `games/quiz/scripts/trace.py <game_id>`) | Self-hosted Langfuse or Arize Phoenix, one trace per game keyed by request ID, 14 days retention |
| Log every rejected input and every failed safety check | Gateway: `register_rejected`, `login_failed`, `rate_limited`, `budget_exceeded`, `origin_rejected`, `internal_auth_failed`, `refresh_reuse_detected`, `reset_rejected` (`gateway/app/routes/auth.py`, `gateway/app/deps.py:33`, `gateway/app/routes/games.py:45`, `gateway/app/main.py:95`). Kitchen: `input_rejected`, `allergy_check_failed`, `malformed_output` (`games/kitchen/app/cleaning.py`, `games/kitchen/app/crew.py`). Mystery stores an injection attempt in the case history but writes no log line for it (`games/mystery/app/graph.py:146-149`) | An `injection_attempt` log line in Mystery; every such event counted on the dashboard |
| Rotate log files and delete old ones on a schedule | When `LOG_DIR` is set each service rotates its file at midnight UTC and keeps 14 old files (`gateway/app/logs.py:57-63`, same in each game) | Logs shipped to a central store with the same 14-day retention |
| Count log lines per level in the dashboard; a jump in errors is an alert | Not built. `level` is on every line | A panel of lines per level per service, and an alert when `ERROR` lines in 5 minutes pass three times the weekly average for that hour |

## Health endpoints

| Service | Route | Answers today | Added in production |
|---|---|---|---|
| Gateway | `GET /api/health` (`gateway/app/main.py:61-63`), also through the page (`web/server/api/[...path].ts:6`) | `{"status": "ok"}`; does not check the database or Redis | A route that checks the database, Redis and each game, polled every 30 seconds |
| Midnight Mansion | `GET /health` (`games/mystery/app/main.py:236-238`) | `{"status": "ok"}` | Whether the model provider answered in the last 5 minutes |
| Fridge Wars | `GET /health` (`games/kitchen/app/main.py`) | `{"status": "ok", "game": "kitchen"}` | The number of rounds queued and cooking |
| Quiz Showdown | `GET /health` (`games/quiz/app/main.py`) | `{"status": "ok", "model": ...}` with `live` or `practice` | The number of games being prepared |

## Not built (summary)

1. A branch rule that makes CI block a merge: the workflow for the tests and the eval harness
   (`.github/workflows/ci.yml`) runs on every push and pull request and both runs on 5 December 2026 passed, but no
   branch protection is set up.
2. A dashboard, and every alert in this file.
3. A trace tool for full prompts and replies.
4. A monthly budget.
5. Token, latency and cost fields in the quiz service's log lines.
6. A log line for injection attempts in Midnight Mansion.
7. Sampling of live games for review, and player feedback.
8. Health checks that test the database, Redis and the model provider.
