# SECURITY.md

AI Arcade: private traffic (brief section 4.4) and account security (brief sections 4.1 and 4.2), as built on
5 December 2026. Each statement about the code names the file that shows it. What was not done is listed in
section 9 with the steps to do it. Where a test result is quoted, the file that holds the output is named.

## 1. Section 4.4: keep the traffic between page and server private

| Rule (brief 4.4) | What is built | Where | Status |
|---|---|---|---|
| HTTPS for anything that crosses a network | The gateway sets `Secure` cookies by default and sends `Strict-Transport-Security` when `COOKIE_SECURE` is true. A Caddy 2.11.9 reverse proxy with a certificate from Caddy's own local authority was run in Docker Compose on 5 December 2026: `https://localhost:3443` answered 200 with `Strict-Transport-Security: max-age=31536000`, and `http://localhost:3080` answered 301 to `https://localhost:3443/`. A browser warns until that authority is trusted, and the checks used a client that skips certificate verification. TLS ends at Caddy. | `gateway/app/config.py:41-44`, `gateway/app/main.py:102-103`, `Caddyfile`, the `caddy` service in `docker-compose.yml` | Run on one computer with a local certificate; see section 2 |
| Safe cookies | `aa_access` and `aa_refresh` are `HttpOnly`, `Secure` and `SameSite=Strict`; the refresh cookie is limited to `/api/auth`. A test checks the flags. | `gateway/app/tokens.py:25-27,97-105`, `gateway/tests/test_accounts.py:186` | Done |
| Nothing secret in an address | Passwords, emails and tokens travel in the body or in cookies. The reset token sits after `#` in the link and the page removes it from the address bar. The request log writes the path only, never the query string. | `gateway/app/routes/auth.py:237-238`, `web/app/pages/reset-password.vue:17-19`, `gateway/app/main.py:106-109` | Done |
| Responses carry only what the page needs | The player view holds ID, username, own email, role and creation date. Validation errors never echo input. Unexpected errors return a fixed sentence and a request ID. A game's 5xx reply is replaced by a fixed sentence. API documentation routes are off. | `gateway/app/routes/auth.py:59-67`, `gateway/app/main.py:50,113-139`, `gateway/app/routes/games.py:80-84` | Done; scan limits in section 3 |
| No caching of private data | `Cache-Control: no-store` on every gateway reply, every game reply and every reply the Nuxt server forwards. | `gateway/app/main.py:35,100-101`, `games/mystery/app/main.py:132`, `web/server/api/[...path].ts:51` | Done |
| Between services | Every service binds to `127.0.0.1` by default. Every game route except `/health` needs `X-Internal-Secret`, compared in constant time, or it answers 403. The gateway's `/internal/*` routes need the same secret. No TLS between services. | `games/*/app/config.py`, `games/mystery/app/main.py:161-172`, `games/kitchen/app/main.py` and `games/quiz/app/main.py` (`internal_only`), `gateway/app/routes/internal.py:19-27` | Done for one computer |
| Do not invent your own scheme | The page does no encryption of its own; requests are plain JSON and privacy is left to TLS. | `web/app/composables/useApi.ts` | Done |
| Know the limit | Game secrets are never sent to the browser: the killer and weapon stay in a file only the judge reads, quiz keys stay in a key store until the round locks. | `games/mystery/app/secret_store.py`, `games/quiz/app/secret_store.py`, tests in section 3 | Done |
| Prove it | One sign-in was captured over HTTP and one over HTTPS with `tcpdump` on 5 December 2026. Over HTTP the email and the password are readable; over HTTPS neither appears. The captures are text files, not Wireshark screenshots. | `docs/security/signin-over-http.txt`, `docs/security/signin-over-https.txt` | Done as text captures; see section 2 |

The Nuxt server calls the gateway, and the gateway calls the games, over plain HTTP on `127.0.0.1`
(`web/nuxt.config.ts:18`, `gateway/app/config.py:60-62`). That traffic does not leave the computer. In Docker
Compose the same calls, and the call from Caddy to the page, are plain HTTP on Docker's private network on the
same host.

## 2. HTTP versus HTTPS capture (text captures in place of screenshots)

**Done on 5 December 2026 as text captures.** The brief asks for capture screenshots here. What follows are lines
from two text captures made with `tcpdump` (a free tool the brief allows), not Wireshark screenshots. The whole
system ran in Docker Compose (Docker Desktop 4.101 on Windows 11). `tcpdump` ran in a small Alpine container that
shared the network of the page container (TCP port 3100) and of the Caddy container (TCP port 3443), while a
throwaway test account signed in once over `http://localhost:3100` and once over `https://localhost:3443`. The
whole captures are `docs/security/signin-over-http.txt` and `docs/security/signin-over-https.txt`. In them, bytes
that are not printable are shown as dots, and the times are those of the container's clock. In the blocks below a
line holding only `[...]` marks lines left out.

Over HTTP the email and the password are readable in the request body (`docs/security/signin-over-http.txt`):

```text
..A;\5.BPOST /api/auth/login HTTP/1.1
Host: localhost:3100
[...]
Content-Type: application/json
[...]
..A;\5.B{"email":"capture_9d3093@example.com","password":"Capture-0712332d4787-Test1"}
```

Over HTTPS the capture holds a TLS handshake and encrypted records only; a search of the file for the email and
for the password finds neither (`docs/security/signin-over-https.txt`):

```text
12:11:20.452250 IP 172.18.0.1.59318 > 172.18.0.10.3443: Flags [P.], seq 517:581, ack 1431, win 131, options [nop,nop,TS val 3516654883 ecr 3828228911], length 64
[...]
...#..#/..........5U..\r..U...Z..X..6 ....b.....E v......z&..x.z-).M...5
[...]
12:11:20.452484 IP 172.18.0.1.59318 > 172.18.0.10.3443: Flags [P.], seq 844:944, ack 1431, win 131, options [nop,nop,TS val 3516654883 ecr 3828228917], length 100
[...]
...#..#5...._."P....S......1...j...T..al...J"...+.zd.._@..*..\.y.,........D...sp7g.......B..,E...x..R..{....
```

One limit. TLS ends at Caddy. The hop from Caddy to the page, inside Docker's private network on the same host,
is plain HTTP. The HTTP capture shows it as its third request: the sign-in made over `https://localhost:3443`
arrives at the page readable, with `Via: 1.1 Caddy` (`docs/security/signin-over-http.txt`):

```text
...y..o.POST /api/auth/login HTTP/1.1
Host: localhost:3443
[...]
Via: 1.1 Caddy
X-Forwarded-For: 172.18.0.1
X-Forwarded-Host: localhost:3443
X-Forwarded-Proto: https
[...]
...y..o.{"email":"capture_9d3093@example.com","password":"Capture-0712332d4787-Test1"}
```

The proxy that was run: the `caddy` service in `docker-compose.yml` is pinned to Caddy 2.11.9, the first release
after the advisories fixed in 2.11.8. The `Caddyfile` has one site, `https://localhost:3443`, with a certificate
from Caddy's local authority, using only `reverse_proxy web:3100` and adding the HSTS header to every reply, and
`http://localhost:3080`, which only redirects to it. On 5 December 2026 `https://localhost:3443` answered 200 with
`Strict-Transport-Security: max-age=31536000` and `http://localhost:3080` answered 301 to
`https://localhost:3443/`. The certificate comes from Caddy's own local authority, so a browser warns until that
authority is trusted; these checks used a client that skips certificate verification, and the header was not
looked at in a browser.

## 3. Response-scan test result

| Secret the brief lists | Scanned by | What the test does |
|---|---|---|
| Password and password hash | `gateway/tests/test_privacy.py:16` | Collects nine replies (register, sign in, `/api/me`, refresh, forgot, failed register, 404, game call, failed reset) and asserts that none holds the password, the stored hash or the text `$argon2` |
| Token hashes | `gateway/tests/test_privacy.py:16`, `gateway/tests/test_accounts.py:234` | Scans the nine replies for the raw reset token; a second test checks that only its hash is stored. The stored hash value is not scanned for |
| Internal secret, JWT secret | `gateway/tests/test_privacy.py:16` | Scans the nine replies for both values |
| Model key | No test | Not scanned. The gateway holds no model key (`gateway/app/config.py` has no such setting); see 9.2 |
| The killer | `games/mystery/tests/test_secrets.py:71` | Plays a case and asserts that no reply holds the secret fields, the seed or any clue not yet found |
| The quiz answer key | `games/quiz/tests/test_key_isolation.py:153` | Plays every round and asserts that no reply, stored game or log line holds a key before its round locks |
| Another player's email | `gateway/tests/test_results_leaderboard.py:208` | Asserts that a leaderboard reply holds no `@` |
| Error stack trace | `gateway/tests/test_privacy.py:16,39`, `gateway/tests/test_games_proxy.py:114` | Scans for `Traceback`; checks that a 422 does not echo input and that a game crash is not passed on |

The gateway scan covers a fixed list of nine replies, not every route.

| Suite | Result on record | Output file | Note |
|---|---|---|---|
| Gateway, whole suite, including `test_privacy.py` | `282 passed, 1 warning in 101.79s`, exit code 0 | `var/gateway-tests-newpc.txt`, 4 December 2026, 20:18 | The gateway's code and tests have not changed since (a `Dockerfile` and a `.dockerignore` were added). The output gives totals, not test names |
| Midnight Mansion, whole suite, including `test_secrets.py` | `51 passed in 10.06s`, exit code 0 | `var/mystery-tests-newpc.txt`, 4 December 2026, 20:18 | Mystery files were edited after this run |
| Quiz Showdown, `test_key_isolation.py` | No saved output found | None | Not on record; see 9.3 |

`var/` is not committed (`.gitignore`), so these output files are not in the repository. The tests were not run
again for this document. To repeat: `cd gateway; .venv\Scripts\python -m pytest tests/test_privacy.py -v`.

## 4. Accounts as built (brief 4.1)

| Feature | As built | Where |
|---|---|---|
| Create account | Email, username, password, password again; all field errors returned together. | `gateway/app/routes/auth.py:84-123` |
| Email checks | Trimmed, format checked with `email-validator`, stored lowercase, unique. | `gateway/app/validation.py:73-82` |
| Username checks | 3 to 20 letters, digits or underscore; unique ignoring case; reserved and offensive names refused. | `gateway/app/validation.py:14,85-96`, `gateway/app/rules/blocked_usernames.txt` |
| Password rules | 10 to 256 characters, not the email or username, not on the common-password list. The rules are served to the page. | `gateway/app/validation.py:15-24,99-120`, `gateway/app/rules/common_passwords.txt` |
| Password storage | Argon2id (`argon2-cffi` 25.1.0 defaults: time cost 3, memory 64 MiB, parallelism 4, 16-byte random salt per password, 32-byte hash). Constant-time verification by the library. | `gateway/app/passwords.py:13-31`, `gateway/requirements.txt`, test `gateway/tests/test_accounts.py:128` |
| Sign in | One error, "Wrong email or password." An unknown email verifies a dummy hash, so both cases do the same work. | `gateway/app/routes/auth.py:126-153`, `gateway/app/passwords.py:15-27` |
| Sessions | Section 6. Sign out revokes this browser's tokens. "Sign out everywhere" raises the token version and revokes every refresh token. | `gateway/app/routes/auth.py:156-188`, `gateway/app/sessions.py:33-46` |
| Forgot password | Always the same reply. The token is 32 random bytes, single use, valid 30 minutes; only its SHA-256 hash is stored. The link is made after the reply is sent. With no mail server the route answers 503 "Password reset is off." | `gateway/app/routes/auth.py:222-255`, `gateway/app/mail.py`, `gateway/app/config.py:50` |
| Reset password | Token checked by hash, expiry and single use; same password rules; all sessions signed out. | `gateway/app/routes/auth.py:258-284` |
| Change password and username | Need the current password; wrong tries are limited to 5 per 15 minutes. | `gateway/app/routes/me.py:43-100` |
| Delete account | Needs the password; the account is deleted and each game is asked to delete the player's games. | `gateway/app/routes/me.py:103-135` |
| Optional (email verification, TOTP) | Not built. | No code |

## 5. Server-side rate limits (brief 4.2)

| What is limited | Limit in the code | Key | Where |
|---|---|---|---|
| Sign in | 5 failures per 15 minutes; a correct sign-in clears the count | IP address and email | `gateway/app/ratelimit.py:29`, `gateway/app/routes/auth.py:134-147` |
| Create account | 10 per hour | IP address | `gateway/app/ratelimit.py:30`, `gateway/app/routes/auth.py:86` |
| Forgot password | 3 per hour | IP address and email | `gateway/app/ratelimit.py:31`, `gateway/app/routes/auth.py:252` |
| Game actions | 30 per minute (reads 120 per minute) | Player ID | `gateway/app/ratelimit.py:34,36`, `gateway/app/routes/games.py:28-41` |
| New games | 10 per hour | Player ID | `gateway/app/ratelimit.py:35`, `gateway/app/routes/games.py:31-32` |
| Model spend | 200,000 tokens per player per day (UTC) | Player ID | `gateway/app/config.py:51`, `gateway/app/routes/games.py:42-48` |

- Method and store: a sliding-window log per key. With `REDIS_URL` set the counts are in Redis, updated by one
  atomic script and shared by every gateway worker. With it empty they are in memory and correct for one process
  only; `README.md` says so (`gateway/app/ratelimit.py:68-180`).
- A hit limit answers 429 with `Retry-After` in seconds and "Too many tries. Try again in N seconds."
  (`gateway/app/deps.py:30-39`); the page reads the header (`web/app/composables/useApi.ts:24-26`).
- `X-Forwarded-For` is believed only from a peer listed in `TRUSTED_PROXIES` (`gateway/app/deps.py:48-64`).
- Tests: `gateway/tests/test_rate_limits.py:17` (the sixth wrong password gets 429, and sign-in works after the
  wait) and `gateway/tests/test_games_proxy.py:57-95`, each against memory and Redis counters.
- All three games report their tokens to the gateway's `/internal/usage`. The quiz service posts the real-model
  tokens of a game once, when the game's preparation ends (`report_usage` in `games/quiz/app/main.py`; tests
  `test_a_games_real_model_tokens_are_reported_to_the_gateways_daily_budget` and
  `test_the_practice_models_report_no_usage` in `games/quiz/tests/test_flow.py`), so a quiz game is counted after
  its calls are made and is never refused part-way. The tests use a stand-in model, not a real call.

## 6. JWT (brief 4.2)

| Item | As built | Where |
|---|---|---|
| What it is | A signed token naming the player; the limiter uses the player ID from it. | `gateway/app/tokens.py`, `gateway/app/routes/games.py:57` |
| Claims | `sub`, `iat`, `exp`, `jti`, `role`, `typ`, `tv` (token version), `iss`, `aud`, all required. | `gateway/app/tokens.py:28,53-65` |
| Lifetime | Access 15 minutes. Refresh 7 days, rotated on each use; a reused refresh token revokes its whole family. | `gateway/app/config.py:48-49`, `gateway/app/routes/auth.py:191-219` |
| Signing | HS256 only; `none` and other algorithms are refused. The gateway does not start with a secret under 32 bytes. | `gateway/app/tokens.py:22,77-95`, `gateway/app/config.py:13-22,68-73` |
| Checks on every call | Signature, expiry, issuer, audience, type, `jti` not revoked, player exists, token version current. | `gateway/app/deps.py:83-98` |
| Where it lives | HttpOnly, Secure, SameSite=Strict cookies; nothing in `localStorage`. | `gateway/app/tokens.py:97-105` |
| Readable, not secret | The payload holds no email, password or key; a test decodes it and checks. | `gateway/tests/test_jwt.py:38` |
| Between services | The gateway forwards `content-type` and `accept` only and adds `X-Internal-Secret`, `X-Player-Id` and `X-Request-Id`. Cookies never reach a game. | `gateway/app/routes/games.py:24,62-67` |
| Revocation | Revoked `jti` values are kept until they expire; the token version ends all of a player's sessions at once. | `gateway/app/sessions.py:33-46` |

Tests: `gateway/tests/test_jwt.py`.

## 7. Headers, cross-site calls and logs

| Item | As built | Where |
|---|---|---|
| Gateway headers | `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a `default-src 'none'` content policy, `Cache-Control: no-store`; no `Server` header. | `gateway/app/main.py:28-36`, `gateway/app/__main__.py` |
| Page headers | `nosniff`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`. No content policy and no HSTS from the page server. | `web/nuxt.config.ts:37-46` |
| Cross-site calls (CORS) | No CORS headers are sent. A state-changing call from an origin not in `ALLOWED_ORIGINS` gets 403. | `gateway/app/main.py:93-96`, `gateway/tests/test_privacy.py:56` |
| Reachable paths and size | The Nuxt server forwards an allow-list of paths; the gateway forwards only `games/` paths; bodies over 64 KiB get 413. | `web/server/api/[...path].ts:5-11`, `gateway/app/routes/games.py:23`, `gateway/app/main.py:91-92` |
| Logs | One JSON object per line. Only fields on an allow-list are written, so a password, token, email or key passed by mistake is dropped. A test checks they are absent. | `gateway/app/logs.py:21-46`, `gateway/tests/test_privacy.py:62,91` |

## 8. Advisories and dependency audits

Done on 5 December 2026 for brief section 4.4: `npm audit` and `pip-audit` were run, and the advisories pages of
Caddy, Nuxt, FastAPI and the model libraries were read. Nothing was upgraded; 8.4 says why and what follows from
it.

### 8.1 Commands run

```text
cd web
npm audit --omit=dev

uvx pip-audit -r gateway/requirements.txt       --no-deps --disable-pip --progress-spinner off -f json -o <file>
uvx pip-audit -r games/mystery/requirements.txt --no-deps --disable-pip --progress-spinner off -f json -o <file>
uvx pip-audit -r games/quiz/requirements.txt    --no-deps --disable-pip --progress-spinner off -f json -o <file>
uvx pip-audit -r games/kitchen/requirements.txt --no-deps --disable-pip --progress-spinner off -f json -o <file>
```

The `pip-audit` runs were made from the repository root, one file at a time, between 20:20 and 20:21. `uvx` ran
pip-audit 2.10.1 from its own cache, so nothing was installed into a service's virtual environment. With
`--no-deps --disable-pip` pip-audit checks exactly the pinned lines of each file against the PyPI advisory
database and resolves nothing further. Every run ended with exit code 0. The JSON output files were written
outside the repository and are not committed.

### 8.2 Audit results

`npm audit --omit=dev` was run in `web/` on 5 December 2026: 10 advisories, 9 moderate and 1 high. The high one is in `tar` (8.0.1 or older), which the page's build tooling pulls in (through `nitropack` and `archiver`); the moderate ones are in `nuxt` 4.7.1's own server and builder packages, `minimatch` and `readdir-glob`. None was fixed: every fix changes the Nuxt version, which was not re-tested before the hand-in.
The `npm ci` summary of 4 December 2026 in `var/npm-ci-newpc.log` gave the same totals: "10 vulnerabilities
(9 moderate, 1 high)".

| Service | Requirements file | Packages audited | Packages skipped | Known vulnerabilities |
|---|---|---|---|---|
| Gateway | `gateway/requirements.txt` | 35 | 0 | 0 |
| Midnight Mansion | `games/mystery/requirements.txt` | 62 | 0 | 0 |
| Quiz Showdown | `games/quiz/requirements.txt` | 91 | 0 | 0 |
| Fridge Wars | `games/kitchen/requirements.txt` | 128 | 0 | 0 |

pip-audit printed "No known vulnerabilities found" for each of the four files, so there is no package, advisory
ID or fixed version to list. One limit showed the same evening: the LiteLLM advisory in 8.3 was published on
5 December 2026 and covers the pinned version, and pip-audit did not report it.

### 8.3 Advisories pages

Each page is the project's "Security advisories" listing on GitHub, opened on 5 December 2026. A listing shows
the title, ID, date and severity of each advisory, not the versions, so an advisory counts as "opened" below only
when its own page was read for the affected and patched versions. Pinned versions are from the requirements
files, `web/package.json` and `docker-compose.yml`.

| Tool | Pinned | What was read | Advisories that touch the pinned version |
|---|---|---|---|
| Caddy (`caddyserver/caddy`) | 2.11.9 | Page 1 of 3 of the listing: 10 advisories, all 10 opened | None. All ten are patched in 2.11.4, 2.11.5 or 2.11.8 |
| Nuxt (`nuxt/nuxt`) | 4.7.1 | Page 1 of 5 of the listing: 10 advisories, all 10 opened | None. Seven are patched in 4.6.4 and three in 4.7.0 |
| FastAPI (`fastapi/fastapi`) | 0.165.1 | The whole listing: 2 advisories, the newer one opened | None. GHSA-f56c-v883-vx8r (17 November 2026, high) is patched in 0.163.2. GHSA-8h2j-cgx8-6xv7 (9 June 2021) was read by title only |
| LangChain (`langchain-ai/langchain`) | `langchain` 1.5.2, `langchain-core` 1.9.0, `langchain-openai` 1.8.6 | The whole listing: 9 advisories, the newest opened | None found. GHSA-gr75-jv2w-4656 (12 June 2026) is patched in `langchain` 1.3.9. The other eight, dated November 2025 to May 2026, were read by title only |
| LangGraph (`langchain-ai/langgraph`) | `langgraph` 1.2.25, `langgraph-checkpoint` 4.3.2, `langgraph-checkpoint-sqlite` 3.1.3, `langgraph-sdk` 0.4.14 | Page 1 of 2 of the listing: 10 advisories, 9 opened (the tenth is for LangGraph JavaScript) | None. See the second table |
| CrewAI (`crewAIInc/crewAI`) | `crewai` 1.15.49 | The whole listing: 2 advisories, both opened | None. GHSA-wp6h-6xxh-g8fp is patched in `crewai` 1.15.31 and GHSA-r7cq-p8qg-7h3w in 1.15.29 |
| Google ADK for Python (`google/adk-python`) | `google-adk` 2.16.0 | The page, which says there are no published security advisories | None |
| LiteLLM (`BerriAI/litellm`) | `litellm` 1.112.1 | Page 1 of 4 of the listing: 10 advisories, all 10 opened | **One: GHSA-mr5r-2ffj-28wp.** The other nine are patched in 1.110.0-rc.2 or earlier |

The advisories whose feature is closest to what this project uses, and the one that covers a pinned version:

| Advisory | Affected and patched versions, as the page gives them | Feature | Used here? |
|---|---|---|---|
| LiteLLM GHSA-mr5r-2ffj-28wp, 5 December 2026, high | `litellm` 1.109.0 up to but not including 1.112.2; patched in 1.112.2. **The pinned 1.112.1 is inside this range** | The LiteLLM proxy's Gemini managed agents routes under `/v1beta/agents`, which let an API key holder make the proxy send requests to other hosts. The page describes the proxy and does not say whether the library alone is affected | No proxy is run. Quiz Showdown imports LiteLLM as a library inside its own process, through ADK's wrapper, and only when real model calls are switched on (`games/quiz/app/agents/models.py`); `docker-compose.yml` has no LiteLLM service |
| LiteLLM, the other nine on page 1 | All patched in 1.110.0-rc.2 or earlier | Proxy endpoints and proxy request handling | Not affected at 1.112.1, and no proxy is run |
| Caddy GHSA-8qx7-j2v2-x6q5, 13 October 2026, low | 2.11.4 and earlier; patched in 2.11.5 | `reverse_proxy`: hop-by-hop headers left on WebSocket upgrade replies | `reverse_proxy` is the one Caddy feature used (`Caddyfile`); 2.11.9 has the fix |
| Caddy, the other nine on page 1 | Patched in 2.11.4, 2.11.5 or 2.11.8 | `file_server`, a `root` built from `{host}`, the `file` matcher and `try_files`, `rewrite`, `php_fastcgi`, `forward_auth`, the request body placeholder | None of these is in the `Caddyfile` |
| Nuxt GHSA-vrh2-cfcx-c3fg and GHSA-jxc9-w3j6-pwp2, 24 November 2026, moderate | Patched in 4.7.0 | Route rules bypassed on catch-all page routes, or not applied to a page's `_payload.json` | The page has one route rule, `'/**'`, which only sets headers (`web/nuxt.config.ts:37-46`), and no catch-all page; 4.7.1 has both fixes |
| Nuxt, the other eight on page 1 | Patched in 4.6.4 or 4.7.0 | An earlier form of the catch-all bypass, the development server, the webpack and rspack builders, payload URLs, errors thrown during server rendering, the experimental Vite server builder, `<NuxtIsland>` | 4.7.1 has the fixes. The project uses the Vite builder and no `<NuxtIsland>` |
| LangGraph GHSA-fjqc-hq36-qh5p and GHSA-g48c-2wqr-h844, checkpoint loading, moderate | `langgraph-checkpoint` 4.1.0 and earlier, patched in 4.1.1; `langgraph` 1.0.9 and earlier, patched in 1.0.10 | Loading saved checkpoints from a persistent checkpointer | Yes, the feature is used: Midnight Mansion keeps checkpoints in SQLite with `AsyncSqliteSaver` (`games/mystery/app/main.py:107`). The pinned versions have both fixes |
| LangGraph GHSA-6hmw-9432-67qq and GHSA-47pj-3jcm-6whg, moderate | `langgraph-checkpoint-sqlite` before 3.1.2 and before 3.1.1 | Namespaces in `SqliteStore` and `PostgresStore` | Not used: the game uses the SQLite checkpointer, not LangGraph's store classes. The pinned 3.1.3 has both fixes |
| LangGraph, the other five opened | `langgraph-sdk` 0.4.5 and earlier, `langgraph` before 1.2.14, `langgraph-checkpoint` before 4.0.0, `langgraph-cli` 0.4.15 to 0.4.31 | The SDK client and its auth decorators, the node cache, `langgraph deploy` | Not used; `langgraph-cli` is not in the requirements file. The pinned versions are past each fix |
| CrewAI GHSA-r7cq-p8qg-7h3w, 23 November 2026, high | `crewai` before 1.15.29 | The default LanceDB memory backend | Not used: the crew is built with `memory=False` (`games/kitchen/app/crew.py:125`); `lancedb` 0.42.1 is installed only as a dependency. The pinned 1.15.49 has the fix |
| CrewAI GHSA-wp6h-6xxh-g8fp, 19 November 2026, high | `crewai` 1.15.30 and earlier; also `crewai-tools` and `crewai-files`, which are not in the requirements file | Tool deserialization, `NL2SQLTool`, file path checks | The pinned 1.15.49 has the fix |
| FastAPI GHSA-f56c-v883-vx8r, 17 November 2026, high | `fastapi` 0.123.2 up to but not including 0.163.2 | Slow handling of many request parameters (denial of service) | Every service is a FastAPI app, so the feature is in use; the pinned 0.165.1 has the fix |

### 8.4 What was done about it

Nothing was upgraded on 5 December 2026 and no requirements file, lock file or image tag was changed. Any upgrade
would need the test suites and the three games run again, which was not done.

- **Matters most: LiteLLM 1.112.1.** It is one patch release behind the fix for GHSA-mr5r-2ffj-28wp. The advisory
  is about routes of the LiteLLM proxy server. This project never starts that proxy, so those routes do not exist
  in the running system, and the finding is judged not reachable here. That judgement rests on the advisory's
  description; the code of 1.112.1 was not read. Next step: pin `litellm` 1.112.2 in
  `games/quiz/requirements.in`, recompile, and run the quiz suite with and without real model calls.
- **Still open from `npm audit`:** the 10 advisories in 8.2. The high one, in `tar`, sits in build tooling, not in
  code that handles a player's request. The moderate ones named against Nuxt 4.7.1's own packages were not
  matched to any of the ten Nuxt advisories read here, which are all patched in 4.7.0 or earlier; where they come
  from was not traced. Next step: run `npm audit` for the advisory IDs, move to the Nuxt release that clears
  them, then build and run the page tests.
- **Does not matter at the pinned versions:** every Caddy, Nuxt, FastAPI, LangChain, LangGraph and CrewAI
  advisory that was opened is patched in a version older than the one pinned, and most concern features this
  project does not use (second table in 8.3). Google ADK has no published advisory. `pip-audit` found nothing in
  316 pinned lines across the four files.
- **Limits of this check:** only the first page of the Caddy, Nuxt, LangGraph and LiteLLM listings was read, and
  nine older FastAPI and LangChain advisories were read by title only (item 1 of section 9). The day's own
  example shows that a clean `pip-audit` run does not prove that no advisory applies.

## 9. Not done

1. **Upgrades, and the rest of the advisory listings.** No dependency was upgraded after the audits in section 8:
   `litellm` stays at 1.112.1, inside the range of GHSA-mr5r-2ffj-28wp (fixed in 1.112.2), and the 10 `npm audit`
   advisories are not fixed. Not read: pages 2 and 3 of the Caddy listing, pages 2 to 5 of the Nuxt listing,
   page 2 of the LangGraph listing and pages 2 to 4 of the LiteLLM listing. Read by title only: FastAPI
   GHSA-8h2j-cgx8-6xv7 and eight LangChain advisories dated November 2025 to May 2026. Steps: read those pages,
   upgrade `litellm` and Nuxt, run the tests again, and run both audits again.
2. **Wider response scan.** Steps: add the model key to the scan in each game's tests, and add one test that
   calls every route allowed in `web/server/api/[...path].ts` on the running system and scans each reply.
3. **Fresh test results.** The results in section 3 are from 4 December 2026 and the quiz suite has none on
   record. Steps: run `python -m pytest` in `gateway/` and each `games/*/` folder and update the table.
4. **TLS between services.** The services have run only on one computer. `docker-compose.yml` describes the
   whole system, with the services talking plain HTTP on the Compose network; it was built and run on
   5 December 2026 on one computer, where a direct POST to each game's own port (8301, 8302, 8303) without the
   internal secret got 403. Caddy also passes requests on to the page over plain HTTP on that network (section 2).
   Separate machines would need TLS.
