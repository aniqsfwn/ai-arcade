# AI Arcade: architecture

This file describes how the parts of AI Arcade are connected, as the code has them on 5 December 2026. Every
statement names the file it was read from. Where the brief asks for something the code does not do, it is listed
under "Not built" at the end and not described as if it existed.

## 1. The parts

| Part | Folder | Framework | Listens on |
|---|---|---|---|
| Web app (pages and server routes) | `web/` | Nuxt 4, Babylon.js for the 3D scenes | `localhost:3100` |
| Gateway (accounts, sessions, rate limits, forwarding, results, leaderboards) | `gateway/` | FastAPI | `127.0.0.1:8300` |
| Midnight Mansion (detective game) | `games/mystery/` | FastAPI in front of LangGraph | `127.0.0.1:8301` |
| Fridge Wars (cooking show) | `games/kitchen/` | FastAPI in front of CrewAI | `127.0.0.1:8302` |
| Quiz Showdown (quiz show) | `games/quiz/` | FastAPI in front of Google ADK (OpenAI through LiteLLM) | `127.0.0.1:8303` |
| PostgreSQL, Redis, Mailpit | `docker-compose.yml` | Docker | `127.0.0.1:5433`, `127.0.0.1:6379`, `127.0.0.1:1025` and `:8025` |

The ports come from `web/nuxt.config.ts` (`devServer`), `gateway/app/config.py`, each game's `app/config.py` and
`docker-compose.yml`.

## 2. Diagram

```text
 Browser (pages, 3D scenes)
    |
    |  same-origin calls to /api/...   cookies aa_access, aa_refresh (HttpOnly)
    v
 Nuxt 4 app, localhost:3100
    web/server/api/[...path].ts   allow-list of paths; passes cookie, content-type, accept, origin;
    |                             adds X-Forwarded-For and X-Request-Id
    |  HTTP to NUXT_GATEWAY_URL (default http://127.0.0.1:8300)
    v
 FastAPI gateway, 127.0.0.1:8300 ---------------------> PostgreSQL 127.0.0.1:5433 (DATABASE_URL)
    gateway/app/main.py            accounts, tokens,      users, refresh_tokens, revoked_tokens,
    gateway/app/deps.py            results                password_reset_tokens, game_results
    gateway/app/routes/*.py                               (SQLite file when DATABASE_URL says sqlite)
    |          |
    |          +----------------------------------------> Redis 127.0.0.1:6379 (REDIS_URL)
    |                                                     rate-limit windows, daily token budget
    |          +----------------------------------------> Mailpit SMTP 127.0.0.1:1025 (password-reset mail)
    |
    |  /api/games/<game>/<path>  becomes  <GAME_URL>/<path>
    |  headers: X-Internal-Secret, X-Player-Id, X-Request-Id
    v
 +---------------------+   +---------------------+   +---------------------+
 | Midnight Mansion    |   | Fridge Wars         |   | Quiz Showdown       |
 | 127.0.0.1:8301      |   | 127.0.0.1:8302      |   | 127.0.0.1:8303      |
 | LangGraph           |   | CrewAI              |   | Google ADK          |
 | var/mystery/        |   | var/kitchen/        |   | var/quiz/data/      |
 |  games.db           |   |  kitchen.db         |   |  games.db           |
 |  checkpoints.db     |   |                     |   |  answer-key files   |
 |  secret files       |   |                     |   |                     |
 +---------------------+   +---------------------+   +---------------------+
    |        |                |        |                |        |
    |        +----------------+--------+----------------+        |
    |        |  back to the gateway (GATEWAY_INTERNAL_URL), with X-Internal-Secret:
    |        |    POST /internal/results   every finished game (all three games)
    |        |    POST /internal/usage     model tokens spent (all three games)
    |        v
    |     gateway
    v
 OpenAI API (the only model provider). With LLM_PROVIDER=fake each game uses its practice model and
 makes no call. The quiz also needs QUIZ_AGENTS_LIVE=true before it makes real calls.
```

Each game keeps its own SQLite files in its data folder (`MYSTERY_DATA_DIR`, `KITCHEN_DATA_DIR`, `QUIZ_DATA_DIR`).
Only the gateway uses PostgreSQL and Redis. With `REDIS_URL` empty the gateway keeps the counters in memory
(`MemoryStore` in `gateway/app/ratelimit.py`), which is correct for one gateway process only.

## 3. The path of one click: asking a suspect a question

The example is the player typing a question to a suspect in Midnight Mansion and pressing Enter.

| Hop | File and function | What happens |
|---|---|---|
| 1. Page | `web/app/components/mystery/MysteryGame.client.vue`, the handler that calls `props.bridge.ask(person.id, text, speak, tone)` | The component clears the old reply and error and calls the bridge. The bridge is built in `web/app/pages/games/mystery/index.vue` with `bridge(() => view.value!.id)` |
| 2. Composable | `web/app/composables/useMystery.ts`, `ask()` | `fetch('/api/games/mystery/games/<id>/ask', { method: 'POST' })` with a JSON body `{suspect, question, tone?}` and `accept: text/event-stream`. The browser adds the `aa_access` cookie by itself because the call is same-origin. If the reply is 401, `ask()` calls `POST /api/auth/refresh` once and sends the question again |
| 3. Nuxt server route | `web/server/api/[...path].ts`, the default `defineEventHandler` | The path after `/api/` must match one of the `ALLOWED` patterns or the reply is 404. The handler copies only `content-type`, `accept`, `cookie` and `origin` (`PASS_REQUEST`), sets `x-forwarded-for` to the socket address and `x-request-id` to a new `req_<16 hex>`, and calls `fetch(gatewayUrl + '/api/' + path + query)` |
| 4. Gateway middleware | `gateway/app/main.py`, `request_context()` | Keeps the request ID if the caller is in `TRUSTED_PROXIES`, refuses bodies over 64 KB (413), refuses a state-changing call whose `Origin` is not in `ALLOWED_ORIGINS` (403), adds the security headers, writes one JSON log line |
| 5. Gateway sign-in check | `gateway/app/deps.py`, `current_player()` | Reads the `aa_access` cookie, calls `TokenService.decode()` in `gateway/app/tokens.py`, checks the token ID is not in `revoked_tokens`, the user still exists and the token version matches. Any failure is 401 |
| 6. Gateway limits | `gateway/app/routes/games.py`, `forward()` then `_check_limits()` | The game name must be in `settings.game_urls` and the rest of the path must match `ALLOWED_PATH` (404 otherwise). `_limit_for()` picks the limit (`GAME_ACTION` for this POST), `store.hit(player_id, limit)` counts it, and for anything but GET the daily token budget is checked. A hit limit is 429 with `Retry-After` |
| 7. Gateway forward | `gateway/app/routes/games.py`, `forward()` | Builds `POST http://127.0.0.1:8301/games/<id>/ask` with only `content-type` and `accept` from the browser plus `X-Internal-Secret`, `X-Player-Id` and `X-Request-Id`. Cookies and the token are not passed on. Timeout is `game_timeout_s` (60 seconds by default) |
| 8. Game checks | `games/mystery/app/main.py`, `ask_route()` with the dependencies `internal_only()` and `player()`, then `ask()` and `owned()` | The secret is compared with `hmac.compare_digest` (403 if wrong), the player ID must look like `AA-XXXXXXXX` (403), and the case must belong to that player (404, the same as a missing case). `acquire()` takes the per-case lock |
| 9. Graph | `games/mystery/app/graph.py`, `route()` then `interrogate()` | `ask()` starts `graph.astream({"action": {"kind": "interrogate", ...}})`. `route()` sends the action to the `interrogate` node, which checks the rules in code (case still open, suspect exists, questions left, text cleaned by `rules.clean_text`), builds the messages with `suspect_messages()` and calls `_ask_model()` |
| 10. Model | `games/mystery/app/graph.py`, `_ask_model()`; `games/mystery/app/llm.py`, `OpenAIModel.stream()` or `FakeModel.stream()` | The reply is streamed from OpenAI through `ChatOpenAI.astream` (timeout `LLM_TIMEOUT_S`, no library retries) and re-cut into words by `words()`. Each word is handed to the graph's stream writer. Token counts are read from the model's reply |
| 11. Back through the game | `games/mystery/app/main.py`, `events()` inside `ask()` | Each word becomes a server-sent event `event: token`. When the node ends, the checkpointer has saved the state, `after_run()` records the model call and posts the tokens to the gateway's `/internal/usage`, and one `event: done` carries `{result, game}` (the public view from `view_of()`) |
| 12. Back through the gateway | `gateway/app/routes/games.py`, `relay()` inside `forward()` | Because the content type is `text/event-stream` the gateway returns a `StreamingResponse` and relays the bytes as they arrive |
| 13. Back through Nuxt | `web/server/api/[...path].ts` | Copies the status, `content-type`, `retry-after`, `cache-control`, `x-request-id` and any `Set-Cookie`, sets `cache-control: no-store`, and relays the stream with `sendStream()` |
| 14. Page | `web/app/composables/useMystery.ts`, `ask()`; `MysteryGame.client.vue` | `ask()` reads the stream, calls `onWord` for every `token` event so the reply appears word by word, and returns the `done` payload. The component emits the new game view to the page |

The other actions (search, files, present, hint, accuse, confirm) take the same path but go through
`useApi().call()` in `web/app/composables/useApi.ts` and return plain JSON instead of a stream.

In Fridge Wars the model is not called during the click. `POST .../cook` returns 202 at once, the round runs as a
background job (`JobRunner` in `games/kitchen/app/jobs.py`, the flow in `games/kitchen/app/crew.py`), and the page
polls `GET .../games/<id>?after=<seq>` for new progress events. In Quiz Showdown the agents prepare the rounds in
the background when the game is created (`prepare_in_background()` in `games/quiz/app/main.py`); answering a
question makes no model call, and code scores it (`games/quiz/app/flow.py`).

## 4. Cookies and tokens

All of this is in `gateway/app/tokens.py`, `gateway/app/sessions.py` and `gateway/app/routes/auth.py`.

| Item | Access token | Refresh token |
|---|---|---|
| Cookie name | `aa_access` | `aa_refresh` |
| Cookie path | `/` | `/api/auth` (the browser sends it only to the sign-in routes) |
| Cookie flags | `HttpOnly`, `SameSite=Strict`, `Secure` when `COOKIE_SECURE` is true (the default) | the same |
| Lifetime | 15 minutes (`access_token_minutes`) | 7 days (`refresh_token_days`) |
| Format | JWT signed with HS256 and `JWT_SECRET` | the same |
| Claims | `sub` (player ID), `iat`, `exp`, `jti`, `role`, `typ` (`access`), `tv` (token version), `iss`, `aud` | the same with `typ` `refresh` and `fam` (family ID) |

- `TokenService.decode()` first reads the header and refuses any algorithm other than HS256, then verifies the
  signature, expiry, issuer `ai-arcade-gateway`, audience `ai-arcade`, that every required claim is present, and
  that `typ` is the expected one.
- `JWT_SECRET` and `INTERNAL_SECRET` must be at least 32 bytes or the gateway does not start
  (`gateway/app/config.py`, `_long_enough`).
- The token holds the player ID and role only. It holds no email.
- Sign in and register call `start_session()`, which issues both tokens, stores the refresh token's ID in
  `refresh_tokens` and sets both cookies.
- `POST /api/auth/refresh` marks the refresh token used and issues a new pair in the same family. Presenting a
  refresh token that was already used or revoked revokes the whole family (`revoke_family()`).
- `POST /api/auth/logout` puts the access token's `jti` in `revoked_tokens` until it expires, revokes the refresh
  token and deletes both cookies. `POST /api/auth/logout-all`, a password change and a password reset call
  `revoke_all_sessions()`, which raises the user's `token_version` so every older token fails the `tv` check.
- How the cookie travels: the gateway sets it in `Set-Cookie`; `web/server/api/[...path].ts` copies every
  `Set-Cookie` header to the browser (`reply.headers.getSetCookie()`); on later calls the browser sends the cookie
  to Nuxt and Nuxt copies the `cookie` header to the gateway. Page scripts cannot read it. When a page is rendered
  on the server, `useRequestFetch()` in `web/app/composables/useApi.ts` passes the browser's cookies to the same
  server route.
- The page keeps no token. `web/app/composables/useSession.ts` only mirrors what `GET /api/me` returns.
  `web/app/middleware/auth.global.ts` sends signed-out visitors to `/login`; it is a convenience, and the gateway
  refuses the call itself.
- Passwords are hashed with Argon2id (`gateway/app/passwords.py`).

## 5. Rate limits

The limits are a sliding window per key, defined in `gateway/app/ratelimit.py` and applied with `enforce()` in
`gateway/app/deps.py` or directly in the route. With Redis the check and the count are one Lua script
(`RedisStore`), so every gateway worker shares the count.

| Limit | Size | Key | Applied in |
|---|---|---|---|
| `login` | 5 failed tries per 15 minutes (a success clears it) | IP and email | `routes/auth.py`, `login()` |
| `register` | 10 per hour | IP | `routes/auth.py`, `register()` |
| `forgot` | 3 per hour | IP and email | `routes/auth.py`, `forgot()` |
| `reset` | 10 per hour | IP | `routes/auth.py`, `reset_password()` |
| `refresh` | 60 per minute | IP | `routes/auth.py`, `refresh()` |
| `account_change` | 5 wrong current-password tries per 15 minutes | player ID | `routes/me.py`, `_confirm_password()` |
| `game_read` | 120 per minute | player ID | `routes/games.py`, every GET |
| `new_game` | 10 per hour | player ID | `routes/games.py`, `POST .../games` |
| `game_action` | 30 per minute | player ID | `routes/games.py`, every other POST or DELETE |
| `leaderboard` | 60 per minute | player ID | `routes/results.py`, `leaderboard()` |
| Daily model budget | `DAILY_TOKEN_BUDGET` tokens per UTC day (200,000 by default) | player ID | `routes/games.py`, `_check_limits()`, on every call that is not a GET |

A refused call is 429 with a `Retry-After` header and the body
`{"error": "Too many tries. Try again in N seconds."}` (`too_many()` in `gateway/app/deps.py`).

The IP is taken by `client_ip()` in `gateway/app/deps.py`. `X-Forwarded-For` is believed only when the direct
caller is listed in `TRUSTED_PROXIES`. The Nuxt server sends the socket address of the browser, and passes a
client-sent `X-Forwarded-For` on only when `NUXT_TRUST_PROXY` is true.

## 6. How a game knows the player, and how results reach the leaderboard

**Gateway to game.** `forward()` in `gateway/app/routes/games.py` sends three headers:

| Header | Value | Checked by the game |
|---|---|---|
| `X-Internal-Secret` | `INTERNAL_SECRET` from `.env` | `internal_only()` in each `games/<game>/app/main.py`, constant-time compare, 403 if wrong |
| `X-Player-Id` | the player ID from the token (`AA-` and 8 characters, made by `new_player_id()` in `gateway/app/sessions.py`) | `player()` in each game's `main.py`, pattern `^AA-[0-9A-Z]{8}$` |
| `X-Request-Id` | the request ID of this click | each game's `context()` middleware puts it in its log lines |

A game trusts the player ID because only a caller with the secret can send it. Every game then checks that the
game or round belongs to that player (`owned()` in mystery and quiz, `own_round()` in kitchen) and answers 404 if
not. The gateway forwards only paths that begin with `games`, so a game's `/internal/...` and `/health` routes
cannot be reached from the page.

**Game to gateway, results.** When a game ends, the service writes the result to an outbox table in its own
database and then sends it:

| Game | Where the result is queued | Sender |
|---|---|---|
| Mystery | `confirm()` in `games/mystery/app/main.py`, after the judge node returns a verdict | `_flush_results()` in the same file |
| Kitchen | `JobRunner._finish()` in `games/kitchen/app/jobs.py` | `_flush_results()` in `games/kitchen/app/main.py` |
| Quiz | `with_game()` in `games/quiz/app/main.py`, when `flow.settle()` reports `finished` | `_flush_results()` in the same file |

Each sender posts to `POST {GATEWAY_INTERNAL_URL}/internal/results` with `X-Internal-Secret`, once straight away
and again every 30 seconds until the gateway answers 200, 201 or 409. The gateway's `record_result()` in
`gateway/app/routes/results.py` validates the body, stores one row in `game_results`, and counts each
`(game, game_id)` once (a unique constraint; a repeat gets 200 with `duplicate: true`). The page has no route that
writes a score.

**Leaderboards.** `GET /api/leaderboard/{game}` (`leaderboard()` in `gateway/app/routes/results.py`) returns the
ranking rule, the top ten (username and player ID, never an email), the caller's own row, and the number of
players. Each game has its own rule in `RULES`. A board is cached for 30 seconds and the cache for a game is
cleared when a new result for it arrives. The contract is also written in `docs/LEADERBOARD.md`.

**Game to gateway, usage.** Mystery (`after_run()`) and kitchen (`_after_round()`) post the tokens of each run to
`POST /internal/usage`; the gateway adds them to the player's daily budget (`record_usage()` in
`gateway/app/routes/internal.py`). Quiz (`report_usage()` in `games/quiz/app/main.py`) posts the real-model tokens
of a game once, when the game's preparation ends; the practice models spend none, so nothing is sent for them.

**Account deletion.** `delete_account()` in `gateway/app/routes/me.py` deletes the user (result rows go with it by
`ON DELETE CASCADE`) and calls `DELETE <GAME_URL>/internal/players/<player_id>` on every game.

## 7. Failure paths

| What goes wrong | Where it is decided | Status and body | What the player sees |
|---|---|---|---|
| Path not on Nuxt's allow-list | `web/server/api/[...path].ts` | 404 | "That could not be found." (`FALLBACK` in `useApi.ts`) |
| Nuxt cannot reach the gateway | `web/server/api/[...path].ts`, the `catch` around `fetch` | 503 | The 503 text from `FALLBACK`: "The game is not available right now. Please try again in a moment." |
| Not signed in, or the access token expired | `current_player()` in `gateway/app/deps.py` | 401, "Please sign in." or "Your session has ended. Please sign in again." | Nothing at first: `useApi().call()` and `useMystery().ask()` call `POST /api/auth/refresh` once and repeat the call. If that also fails the error is shown, and the route guard sends the player to `/login` on the next navigation |
| Cross-site POST | `request_context()` in `gateway/app/main.py` | 403, "Forbidden." | The message is shown as the error |
| Rate limit hit | `_check_limits()` in `gateway/app/routes/games.py`, `too_many()` | 429 with `Retry-After: N` | "Too many tries. Try again in N seconds." (`toFailure()` in `useApi.ts`); for a question to a suspect, "Too many questions too quickly. Try again in N seconds." (`useMystery.ts`) |
| Daily model budget used up | `_check_limits()` | 429 with `Retry-After` set to the seconds until midnight UTC | The same 429 messages as above |
| Body too large | `request_context()` (64 KB) or `forward()` (32 KB) | 413 | "That request is too large." |
| A game rule is broken (no questions left, unknown suspect, round already cooking) | `rules.RuleError` in mystery and kitchen, `flow.FlowError` in quiz, `ApiError` in each game | 400, 404, 409 or 422 with `{"error": "..."}`; the gateway passes 4xx replies through unchanged | The game's own sentence, for example "You have no questions left. Search, read the files, or accuse." |
| Model slow or failing, mystery | `_ask_model()` in `games/mystery/app/graph.py`: one retry if nothing was said yet, then outcome `timeout` | 200; the stream carries a scripted in-character line and the normal `done` event | The suspect gives a scripted line. No question is charged and the case state is unchanged except for a `model_failed` history entry |
| Model slow or failing, kitchen | `JobRunner._run()` and `_fail()` in `games/kitchen/app/jobs.py`; the whole round must end within `KITCHEN_JOB_TIMEOUT_S` (240 seconds by default) | The click already got 202. The round's status becomes `failed` with a message, and nothing is served | On the next poll the page shows the stage label "The kitchen had a problem" (`KitchenGame.client.vue`) |
| Model slow or failing, quiz | `prepare_in_background()` and `fill_from_bank()` in `games/quiz/app/main.py` | No error status: rounds the agents could not write are filled from the fixed question bank | The show goes on with bank questions |
| Game does not answer in `game_timeout_s` (60 s) | `forward()`, `httpx.TimeoutException` | 504, "The game is taking too long to answer. Please try again." | That sentence |
| Game service is down | `forward()`, `httpx.HTTPError` | 503, "The game is not available right now. Please try again in a moment." | That sentence |
| Game answers 5xx | `forward()` | 502, "The game had a problem. Your game is saved; please try again." The game's own 500 body is not passed on | That sentence |
| Stream breaks half way through a reply | `relay()` in `forward()` logs `stream_cut`; the game's `events()` sends `event: error` if the graph raised | The status was already 200 | "The conversation was interrupted." (`useMystery.ts`) |
| Unexpected error in the gateway | `unexpected_error()` in `gateway/app/main.py` | 500, "Something went wrong. Please try again." with the request ID, no stack trace | That sentence |
| Password reset mail is not set up | `forgot()` in `gateway/app/routes/auth.py` when `SMTP_HOST` is empty | 503, "Password reset is off." | The login page reads `reset_enabled` from `GET /api/auth/rules` and shows "Password reset is off on this arcade." |

Where each page shows the message: `failure` and the `notice bad` block in `web/app/pages/games/mystery/index.vue`,
`talkError` in `MysteryGame.client.vue`, `notice` and `failure` in
`web/app/components/kitchen/KitchenGame.client.vue` and `web/app/components/quiz/QuizShow.vue`.

Every service writes one JSON log line per request with the same request ID (`logs.py` in each service), so one
click can be followed from the gateway into the game.

## 8. Endpoints

### 8.1 Nuxt server route

There is one server route, `web/server/api/[...path].ts`. It forwards a call only if the path after `/api/`
matches one of these patterns:

| Pattern | Covers |
|---|---|
| `health` | gateway health |
| `auth/(rules\|register\|login\|logout\|logout-all\|refresh\|forgot\|reset)` | accounts |
| `me`, `me/password`, `me/username`, `me/delete` | the player's own account |
| `games/(mystery\|kitchen\|quiz)/games` followed by up to three more segments of letters, digits, `_` or `-` | the three games |
| `leaderboard/(mystery\|kitchen\|quiz)` | the three boards |

### 8.2 Gateway (`gateway/app/main.py` and `gateway/app/routes/`)

| Method | Path as the browser calls it | What it does | Who may call it |
|---|---|---|---|
| GET | `/api/health` | Returns `{"status": "ok"}` | Anyone |
| GET | `/api/auth/rules` | Password and username rules for the sign-up form, and whether password reset is on | Anyone |
| POST | `/api/auth/register` | Creates an account and signs in (201) | Anyone; 10 per hour per IP |
| POST | `/api/auth/login` | Signs in; one generic error for a wrong email or password | Anyone; 5 failures per 15 minutes per IP and email |
| POST | `/api/auth/logout` | Revokes this browser's tokens and deletes the cookies | Anyone (acts on the cookies sent) |
| POST | `/api/auth/logout-all` | Signs the player out on every device | Signed-in player |
| POST | `/api/auth/refresh` | Swaps the refresh token for a new pair of tokens | Holder of a valid `aa_refresh` cookie; 60 per minute per IP |
| POST | `/api/auth/forgot` | Sends a reset link if the email has an account; the reply is always the same | Anyone; 3 per hour per IP and email |
| POST | `/api/auth/reset` | Sets a new password from a single-use link token and signs out every session | Holder of a valid reset token; 10 per hour per IP |
| GET | `/api/me` | The signed-in player's ID, username, email, role and creation date | Signed-in player |
| POST | `/api/me/password` | Changes the password; other devices are signed out | Signed-in player with the current password |
| POST | `/api/me/username` | Changes the username | Signed-in player with the current password |
| POST | `/api/me/delete` | Deletes the account, its results and its saved games in every game | Signed-in player with the password |
| GET, POST, DELETE | `/api/games/{game}/{path}` | Forwards to the game service (sections 8.3 to 8.5) | Signed-in player; limits in section 5 |
| GET | `/api/leaderboard/{game}` | Top ten, the caller's own rank and the ranking rule for `mystery`, `kitchen` or `quiz` | Signed-in player; 60 per minute |
| POST | `/internal/usage` (not under `/api`, not forwarded by Nuxt) | Adds a game's spent model tokens to the player's daily budget | Callers with `X-Internal-Secret` (the game services) |
| POST | `/internal/results` (not under `/api`, not forwarded by Nuxt) | Records one finished game for the leaderboard: 201 first time, 200 for a repeat, 409 if the player is gone or the game belongs to another player | Callers with `X-Internal-Secret` (the game services) |

The gateway serves no API documentation pages (`docs_url`, `redoc_url` and `openapi_url` are `None`).

### 8.3 Midnight Mansion (`games/mystery/app/main.py`)

The browser path is `/api/games/mystery` followed by the service path. All game routes need the internal secret
and the player ID from the gateway, so only a signed-in player can reach them, and only for their own cases.

| Method | Path as the browser calls it | What it does |
|---|---|---|
| POST | `/api/games/mystery/games` | Generates a new case and returns its public view (201). Body: `difficulty` (`auto`, `easy`, `normal`, `hard`) |
| GET | `/api/games/mystery/games` | Lists the player's cases, newest first |
| GET | `/api/games/mystery/games/{id}` | The public view of one case |
| GET | `/api/games/mystery/games/{id}/npcs` | Clock, act and where the characters are |
| POST | `/api/games/mystery/games/{id}/ask` | Asks a suspect a question; the reply is a server-sent event stream. Body: `suspect`, `question`, optional `evidence_ids`, `tone` |
| POST | `/api/games/mystery/games/{id}/interrogate` | The same handler as `ask` under the brief's action name |
| POST | `/api/games/mystery/games/{id}/search` | Searches an object in a room. Body: `room`, `object` |
| POST | `/api/games/mystery/games/{id}/files` | Searches the case files. Body: `query` |
| POST | `/api/games/mystery/games/{id}/present` | Shows one piece of found evidence to a suspect. Body: `suspect`, `evidence_id` |
| POST | `/api/games/mystery/games/{id}/hint` | Gives the next hint |
| POST | `/api/games/mystery/games/{id}/world` | Saves changes to objects in the 3D house. Body: `changes` |
| POST | `/api/games/mystery/games/{id}/board` | Saves the evidence board. Body: `pins`, `links`, `notes` |
| POST | `/api/games/mystery/games/{id}/accuse` | Prepares an accusation; the graph pauses and the reply asks "Are you sure?". Body: `suspect`, `weapon`, `evidence_ids` |
| POST | `/api/games/mystery/games/{id}/accuse/confirm` | Resumes the paused graph. With `confirm: true` the judge decides and the result is queued for the leaderboard |

Service-only routes, not reachable from the browser: `GET /health` (anyone who can reach port 8301) and
`DELETE /internal/players/{player_id}` (internal secret; deletes the player's cases, checkpoints and secret files).

### 8.4 Fridge Wars (`games/kitchen/app/main.py`)

| Method | Path as the browser calls it | What it does |
|---|---|---|
| GET | `/api/games/kitchen/games/catalogue` | The fridge contents, the allergen list, the units and the rules |
| POST | `/api/games/kitchen/games` | Opens a new round (201), or returns the player's open round (200, `resumed: true`) |
| GET | `/api/games/kitchen/games` | Lists the player's rounds and the active one |
| GET | `/api/games/kitchen/games/{id}` | The round and its progress events; `?after=N` returns only events after number N |
| POST | `/api/games/kitchen/games/{id}/draft` | Saves the ingredients and allergies chosen so far |
| POST | `/api/games/kitchen/games/{id}/cook` | Cleans the input and starts the cooking job (202) |
| DELETE | `/api/games/kitchen/games/{id}` | Abandons a round that is not cooking |

Service-only routes: `GET /health` and `DELETE /internal/players/{player_id}` (internal secret).

### 8.5 Quiz Showdown (`games/quiz/app/main.py`)

| Method | Path as the browser calls it | What it does |
|---|---|---|
| POST | `/api/games/quiz/games` | Creates a game and starts preparing its rounds (201), or returns the player's open game (200) |
| GET | `/api/games/quiz/games` | Lists the player's games, newest first |
| GET | `/api/games/quiz/games/{id}` | The public view; rounds are settled by the server's clock on every read |
| POST | `/api/games/quiz/games/{id}/open` | Opens a round and starts its timer. Body: `round` |
| POST | `/api/games/quiz/games/{id}/answer` | The player's one answer for a round. Body: `round`, `option`, `nonce` |

Service-only routes: `GET /health` and `DELETE /internal/players/{player_id}` (internal secret).

## 9. Not built

These are things the brief asks for that the code does not have, or has only in part, on 5 December 2026.

- **HTTPS.** Built in part: run on one computer with a local certificate. A `Caddyfile` and a `caddy` service in
  `docker-compose.yml` (Caddy 2.11.9, `https://localhost:3443` in front of the page with a certificate from Caddy's
  local authority, the HSTS header, and `http://localhost:3080` redirecting to it) were run on 5 December 2026:
  `https://localhost:3443` answered 200 with the HSTS header and `http://localhost:3080` answered 301 to it. A
  browser warns until Caddy's local authority is trusted. There is no development HTTPS setting in
  `web/nuxt.config.ts`. TLS ends at Caddy: every hop behind it (Caddy to the page, the page to the gateway, the
  gateway to the games) is plain HTTP on the local machine or on Docker's private network. Cookies are `Secure`
  when `COOKIE_SECURE` is true, the gateway then also sends the HSTS header, and `NUXT_TRUST_PROXY` and
  `TRUSTED_PROXIES` exist.
- **Whole system in Docker Compose.** Built and run on 5 December 2026, on one Windows 11 machine with Docker
  Desktop 4.101 and on the practice models only. `docker-compose.yml` describes the whole system: the page, the
  gateway, the three games, PostgreSQL, Redis, Mailpit and Caddy. `gateway/`, `web/`, `games/mystery/`,
  `games/kitchen/` and `games/quiz/` each have a `Dockerfile`; all five images were built, all nine services came
  up, every health check passed (Caddy has none) and a smoke test through the page passed (`README.md`, state
  table). It has not been run on Linux or macOS.
- **Leaderboard cache on account deletion.** Deleting an account removes the player's result rows, but
  `delete_account()` does not clear the 30-second board cache, so a deleted player can stay on a board for up to
  30 seconds.
- **Player build, untested parts.** The build exists (`player/build.py`, `player/launcher.py`, the install files and
  `.github/workflows/release.yml`) and the Windows folder was tested on 5 December 2026 on the practice model. Not
  tested: a machine with no Python or Node.js installed, the "Install AI Arcade.cmd" script, the "Test key" button
  with a real key, sending real mail, and the Linux build (see the Releases page).
- **Larger mansion.** Midnight Mansion as handed in has two playable rooms (library and study) joined by a small
  hall, and three people can be met in 3D; the rest of the house in its design is not built (`docs/handin/mystery.md`,
  "Known gaps").
- **Email verification and a second sign-in step (TOTP).** The brief marks both optional. Neither is built.
