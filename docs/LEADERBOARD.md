# Results and leaderboards: contract between the games and the gateway

Code: `gateway/app/routes/results.py` (table `game_results`). Tests: `gateway/tests/test_results_leaderboard.py`.
Written 2026-12-04.

## 1. A game reports a finished game

`POST {GATEWAY_INTERNAL_URL}/internal/results`, header `X-Internal-Secret: <INTERNAL_SECRET>`, JSON body.

Only callers holding the internal secret are accepted (403 otherwise). The page can never reach this route: Nuxt
forwards only `/api/*`, the gateway forwards to games only paths under `games/`, and there is no
`POST /api/leaderboard/...`.

Common fields:

| Field | Type | Rule |
|---|---|---|
| `game` | `"mystery"`, `"kitchen"` or `"quiz"` | selects the body shape below |
| `game_id` | string | the game's own ID for this finished game, 8–64 characters `A-Z a-z 0-9 _ -` |
| `player_id` | string | the player ID the gateway passed in `X-Player-Id`, `AA-` + 8 characters |

Per game (unknown extra fields are ignored, so a service can send more than this):

| Game | Fields | Sent today by |
|---|---|---|
| mystery | `solved` (bool), `questions_used` (int ≥ 0), `hints_used` (int ≥ 0, optional) | `games/mystery/app/main.py` |
| kitchen | `served` (bool), `score` (int 0–100, the critic score counted for the board), `redos` (int 0–10), `attempts` (int, optional) | `games/kitchen/app/jobs.py` |
| quiz | `points` (int ≥ 0), `correct`, `wrong`, `unanswered` (ints, optional), `won` (bool, optional) | `games/quiz` (to be built) |

Replies:

| Status | Body | Meaning for the sending service |
|---|---|---|
| 201 | `{"recorded": true}` | counted |
| 200 | `{"recorded": false, "duplicate": true}` | already counted earlier: mark it reported |
| 409 | `{"error": "..."}` or `{"recorded": false, "error": "No such player."}` | that `game_id` belongs to another player, or the account was deleted: stop retrying |
| 422 | `{"error": "Some fields are missing or not valid.", ...}` | the body is wrong: count the attempt, give up after your cap |
| 403 | `{"error": "Forbidden."}` | wrong or missing internal secret |

Each `(game, game_id)` is counted **once**, however often the same report arrives (also when two copies race).
The existing outboxes in mystery and kitchen already treat 200, 201 and 409 as "done", so both work unchanged.

## 2. The page reads a board

`GET /api/leaderboard/{game}` with the session cookie (Nuxt already forwards `leaderboard/(mystery|kitchen|quiz)`).
Signed-in players only (401 otherwise); unknown game 404; 60 reads per minute per player (429 with `Retry-After`).

```json
{
  "game": "quiz",
  "rule": "Most total points across finished games, then most games finished.",
  "top": [{"rank": 1, "username": "alice", "game_id": "AA-7KQ2M9XD", "points": 900, "games_finished": 2, "shows_won": 1}],
  "me": {"rank": 13, "username": "bob", "game_id": "AA-AB12CD34", "points": 100, "games_finished": 1, "shows_won": 0},
  "players": 13,
  "cached_seconds": 30
}
```

`game_id` in a board row is the player's public Game ID (their player ID), never an email. `top` holds at most ten
rows; `me` is the signed-in player's own row even outside the top ten, or `null` before their first finished game.
The board may be up to 30 seconds old, except that a new result for that game is visible at once.

## 3. Ranking rules (from the brief, section 3)

| Game | Order | Row fields |
|---|---|---|
| mystery | most cases solved, then fewest questions used on solved cases | `cases_solved`, `questions_used`, `games_finished` |
| kitchen | highest total of critic scores for served dishes, then fewest redos on served dishes | `critic_total`, `redos`, `dishes_served`, `games_finished` |
| quiz | most total points across finished games, then most games finished | `points`, `games_finished`, `shows_won` |

Final tie-breaks for every game: whoever reached the total first (earlier latest finish), then username, so the
order is stable.

## 4. Privacy

Result rows reference the player with `ON DELETE CASCADE`: deleting an account removes the player from all three
boards (within the 30-second cache). Boards never contain an email.
