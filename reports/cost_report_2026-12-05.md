# Cost and latency report, 2026-12-05

Model: `gpt-6-luna`. Prices from `.env`: $0.1 per million input tokens and $0.5 per million output tokens. Every number below is computed by `report.py` from the rows of `cost_report_2026-12-05.csv` (one row per model call; the warm-up game of each batch is not in the file). Percentiles use linear interpolation between closest ranks. The length of a game is the time from the start of its first model call to the end of its last.

Check: 732 of 732 rows have a cost equal to tokens times price.

## Midnight Mansion (LangGraph)

| Measure | Value |
|---|---|
| Games counted | 20 |
| Model calls per game | 5 average, 5 maximum |
| Latency per call | 0.958 s average, 0.992 s p50, 1.846 s p95 |
| Latency per whole game | 4.894 s average, 6.383 s p95 |
| Tokens per game | 1618.1 input, 197.6 output, average |
| Cost per game | $0.000261 average, $0.000382 most expensive run |
| Error rate | 0.0 percent of calls |
| Retry rate | 0.0 percent of calls |
| Estimated cost per 100 games | $0.0261 |
| Estimated cost per 1,000 games | $0.26 |
| Step that costs the most | `interrogate`, 82 percent of this game's cost |

### Notes

The rows above are one real batch of the brief's scenario (5 December, 20:32): 20 games of three questions, one room search, one file search and one accusation, 100 calls, all ok, $0.0052 (and a warm-up game, not written, of 5 calls).
Latency per player action, measured at the service in that batch (`report_rows.py --times`, in-process: no gateway, page or browser hop; nearest-rank p50 and p95 over 60 questions and 20 of each search):
asking a question, to the first word: p50 0.79 s, p95 1.59 s; to the whole reply: p50 1.19 s, p95 1.98 s. The first word is timed where the model's first chunk reaches the service.
searching a room: p50 0.020 s, p95 0.041 s (no model call); consulting the files: p50 0.98 s, p95 1.38 s, almost all of it the two embedding calls (each p50 0.47 s, p95 0.71 s).
The interrogate step costs the most: 81.8 % of the batch's cost from 60 of its 100 calls, about $0.000071 a call. It is the only chat-model call, with a long prompt (382 input tokens on average: the person's character, situation and facts) and a short reply (66 output tokens); input made up 53.7 % of its cost and output 46.3 %.
The file search's two embedding calls (the case files once per game, about 468 tokens, then the query) are 18.2 % of the cost; .env has no embedding price, so they are priced at the chat model's input price, which overstates them.
No change that cuts cost or latency was measured by re-running.

## Fridge Wars (CrewAI)

| Measure | Value |
|---|---|
| Games counted | 20 |
| Model calls per game | 9.45 average, 10 maximum |
| Latency per call | 4.503 s average, 3.877 s p50, 7.593 s p95 |
| Latency per whole game | 42.996 s average, 46.953 s p95 |
| Tokens per game | 11246.4 input, 5291.9 output, average |
| Cost per game | $0.003771 average, $0.004372 most expensive run |
| Error rate | 0.0 percent of calls |
| Retry rate | 0.0 percent of calls |
| Estimated cost per 100 games | $0.3771 |
| Estimated cost per 1,000 games | $3.77 |
| Step that costs the most | `create_recipe`, 57 percent of this game's cost |

### Notes

The rows above are the brief's scenario: 20 real rounds of one standard list of five ingredients (chicken breast, potatoes, carrots, onion, garlic; no allergy), recorded on 5 December 2026 between 20:42 and 20:57: 189 calls, no failed call. The timing figures and the tested change below come from an earlier batch of 20 real rounds with 20 different fridges, recorded the same evening (171 calls, $0.0676).
Latency per player action was measured on that earlier batch, from each round's stored event times; "on screen" replays those same event times through the page's show code with no model call.
From Cook to the first verdict: p50 15.3 s and p95 23.9 s at the service, and p50 19.1 s and p95 29.4 s on screen.
From Cook to the end of the round: p50 41.4 s and p95 51.1 s at the service, and p50 49.6 s and p95 58.1 s on screen, where every beat is shown for long enough to read.
The chef's recipe step costs the most (the table above gives its share in these rows; in the earlier batch it was 56 percent, $0.038187 of the counted rounds). It runs on every try, sends the largest prompt (the fridge, the staples, the rules, and on a redo the critic's notes and the dish he tasted) and writes the longest answer (a whole recipe with every step).
Tested change, on-screen latency: the show now holds each beat for its reading time, skips a waiting beat once its result has arrived, and hurries while the kitchen is ahead.
Replaying the same 20 rounds through the show code before and after this change:
- Cook to the first score on screen fell from p50 29.7 s and p95 38.3 s to p50 19.1 s and p95 29.4 s.
- Cook to the end of the show fell from p50 87.8 s and p95 89.0 s to p50 49.6 s and p95 58.1 s.
Cost moved the other way across the three batches, because fixes to the dish check let more tries reach the critic: $0.00260, then $0.00290, then $0.00338 per game.

## Quiz Showdown (Google ADK)

| Measure | Value |
|---|---|
| Games counted | 20 |
| Model calls per game | 22.15 average, 27 maximum |
| Latency per call | 1.823 s average, 1.715 s p50, 3.165 s p95 |
| Latency per whole game | 7.289 s average, 10.273 s p95 |
| Tokens per game | 5974.2 input, 2667.9 output, average |
| Cost per game | $0.001931 average, $0.002465 most expensive run |
| Error rate | 0.0 percent of calls |
| Retry rate | 0.2 percent of calls |
| Estimated cost per 100 games | $0.1931 |
| Estimated cost per 1,000 games | $1.93 |
| Step that costs the most | `writer`, 37 percent of this game's cost |

### Notes

The rows above are the second per-call run (20 games, 443 calls, $0.0380, no failed call, one retry), made after the fix below. The first run stopped after 6 games on three model failures in a row: writer and contestant replies were cut off at output caps set too low (120 and 400 tokens); the caps were raised (contestant 300, writer 900, checker 300, host 400) and the run was repeated from the start. In these rows the longest writer reply was 737 tokens and the longest contestant reply 219, so the old caps would have cut both.
Latency per player action, from one live game played through the page on 5 December: starting a game took 14.8 s at the service, because all 20 model calls for that game were made then (the page waited 15.2 s from Start to the first round); opening a round took about 10 ms, answering about 10 ms and reading the game about 1.4 ms. That game was too short to give p50 and p95.
In an earlier 20-game batch (5 December, run in-process without the page), starting a game took 149.6 ms at p50 and 756.6 ms at p95, opening a round 12.6 ms and 28.5 ms, and answering 12.7 ms and 27.6 ms, because the game is now created at once and prepared in the background; its first round was ready 5.1 s after Start at p50 (games 2 to 20).
The question writer costs the most: 36.0 % of the cost in these rows from 23 % of the calls. It sends the longest prompt (317 input tokens on average) and writes the longest reply (205 output tokens: the question, four options and an explanation), and output tokens cost five times as much as input tokens, making up 68.5 % of all cost. Its calls are also the slowest (2.25 s at p50, 3.29 s at p95).
The contestants come second (28.6 %) because there is one call per contestant per round; the checker is the cheapest (14.6 %, 56 output tokens a call).
A measured change that cut the wait: the five rounds are prepared in parallel instead of one after another. In these rows a game's calls take 37.8 s added end to end (p50), but the first call's start to the last call's end is 6.5 s (p50; 5.4 to 10.0 s), about 5.8 times faster for the same calls and the same cost.

The rows above were recorded on 5 December 2026 at about 21:08 (20 games, 443 calls, no failed call), on the code as handed in. The batch plays a fixed plan of 20 games (`games/quiz/tools/batch/games.json`) so that runs can be compared; in that plan each game has one or two AI contestants (seven contestant calls a game on average). A game started from the page now has three AI contestants by default, which is fifteen contestant calls, so a default game costs more than the table shows: about eight more contestant calls, roughly $0.0006 at the prices above. The timing figures above come from the earlier batches named there.

## Whole arcade

| Measure | Value |
|---|---|
| Games counted | 60 |
| Model calls | 732 |
| Total cost of this report | $0.119252 |
| Cost per game, all games together | $0.001988 |
| Latency per call | 2.397 s average, 1.827 s p50, 6.44 s p95 |
| Error rate | 0.0 percent of calls |
| One game of each, per 100 players | $0.5963 |
| One game of each, per 1,000 players | $5.96 |
