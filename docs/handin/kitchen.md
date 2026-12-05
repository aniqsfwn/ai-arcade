# Fridge Wars

Fridge Wars is a cooking show. The player picks what is in their fridge and declares any allergies. A crew of four
AI agents then inspects the order, writes a recipe, reviews its nutrition and judges the dish, while code decides
every outcome. A dish is served only when it is safe, uses only what the player picked and reaches the pass mark.

## Framework and why

Fridge Wars uses CrewAI on OpenAI. I chose it because the game is a small kitchen brigade:
- four agents with clear roles (Pantry Inspector, Head Chef, Nutritionist, Food Critic);
- a fixed order of work;
- a decision by code between their turns.

CrewAI's Flow gives that order directly: inspect, cook, check and judge, then serve, redo or refuse. Its agents and
tasks give each role its own instructions. I run each agent as a crew of its own with exactly one task. That means:
- no delegation, memory, tools or retries of its own (`games/kitchen/app/crew.py`, `_agent` and `run_agent`);
- no agent ever sees another agent's hidden context;
- every model call goes through one wrapper that I control and record (`games/kitchen/app/llm.py`).

## How to play

1. Sign in on the arcade and open Fridge Wars (`/games/kitchen`).
2. Click the fridge, or the "Open the fridge" button, and pick 1 to 12 items. You can also type something that is not
   on the shelves, such as "leftover curry".
3. Close the fridge, tick any allergies (up to 10), and press Cook.
4. Watch the show:
   - Ida Frost checks your items and sets aside anything that is not food or is not safe for you;
   - Rocco Fiamma writes a recipe and cooks it;
   - Dr Juniper Lake reviews the nutrition;
   - the kitchen checks every allergy;
   - Montague Velour tastes the dish and scores it out of 10.

   If he scores it below the pass mark of 7, the dish is sent back. Rocco gets two more tries.
5. The result card says whether the dish was served and why, in plain words, and has a line for each of the four. When
   you declared an allergy, it also says what was checked ("You declared: milk. Every try (3) was checked: safe.").
6. "Cook again" starts a new round, and "See the leaderboard" opens the kitchen's board. A "Fast forward" button plays
   the show at twice its pace.

## Ranking rule and why

**The rule.** A served dish earns the critic's score as points, so 7 to 10. A refused or failed round earns nothing
(`games/kitchen/app/rules.py`, `leaderboard_points`; test `test_only_served_dishes_score_points`). The board ranks
players by:
- first, the highest total of critic scores for served dishes;
- then, fewest redos on served dishes (`docs/LEADERBOARD.md`).

**Why.** The total rewards both cooking often and cooking well. The tie-break rewards a player whose picks let the chef
succeed at the first try. Only served dishes count, because an unsafe or off-pantry dish must never be worth
anything, however it tastes.

## Harness answers

**What the model must never see.**
- The Head Chef, the Nutritionist and the Critic never see the player's own wording. They see only:
  - pantry IDs with the kitchen's own food names;
  - amounts code wrote;
  - the allergen labels to avoid.
- Only the Pantry Inspector reads the player's entries. Its answer is limited to "food or not" plus one name from the
  kitchen's food list, a JSON-schema enum (`games/kitchen/app/crew.py`, module docstring and `inspect_pantry`).
- The Critic sees only the recipe as code rendered it (`CriticInput`). He never sees allergies, scores, redo counts or
  any game state.
- An allergen item is set aside before the chef sees the fridge.
- Tests:
  - `test_player_wording_never_reaches_the_chef_or_the_critic`;
  - `test_instructions_typed_by_the_player_never_reach_a_model`;
  - `test_allergens_in_the_fridge_never_reach_the_chef`;
  - `test_steering_text_from_the_chef_is_replaced_before_the_critic` (all in `games/kitchen/tests/test_flow.py`).

**What Python decides and what the model decides.**
- Python decides everything that counts (`games/kitchen/app/rules.py` and `games/kitchen/app/safety.py`):
  - which entries are food, and which lexicon food each one is;
  - whether a dish is safe for the declared allergies;
  - whether it used only the fridge and the staples;
  - the pass mark, the redo cap, serve, redo or refuse;
  - the points.
- The models write words: a pantry report, a recipe built from allowed IDs, a nutrition review, and a score with a
  reason. The score is clamped to 0 to 10 and compared with the pass mark by code.
- An unsafe dish is never served, whatever its score, and the critic never tastes it.
- Tests: `test_decide`, `test_scores_are_clamped` (`tests/test_rules_and_allergens.py`), and
  `test_every_food_of_a_group_is_refused_in_every_place` (`tests/test_safety.py`).

**How a model reply is checked.** Every call asks for strict JSON-schema output. The chef's schema lists the round's
allowed pantry and staple IDs as an enum, so he cannot name anything else (`games/kitchen/app/schemas.py`,
`chef_shape`).
- Code parses each reply with pydantic and checks it with a checker per agent (`crew.run_agent`).
- A malformed reply is asked again once, telling the model what failed. An empty reply is also asked again once.
- After that, the round fails kindly.
- The chef's free text (the dish name and a one-sentence description) is read word by word:
  - every food it names is checked against the allergies;
  - every word must be a lexicon food or a plain cooking word;
  - an allergen written in disguise refuses the dish;
  - any other unreadable word replaces the description with one code writes.
- Tests:
  - `test_malformed_output_twice_fails_the_round`;
  - `test_an_empty_reply_is_asked_once_more_and_its_tokens_count`;
  - `test_a_disguised_allergen_in_the_description_is_refused`;
  - `test_digits_and_symbols_never_reach_the_critic`.

**What happens when the model fails or times out.**
- A call that times out, errors, or fails twice ends the round as "failed", with a plain message. The player loses
  nothing, and no points are counted.
- A whole round has a deadline (`KITCHEN_JOB_TIMEOUT_S`, 240 s by default), after which it is stopped.
- A service restart marks unfinished rounds failed and never resumes them.
- Tests:
  - `test_a_model_timeout_fails_the_round`;
  - `test_the_round_deadline_fails_the_job_and_stops_it`;
  - `test_a_restart_fails_unfinished_rounds_and_never_resumes_them`;
  - the eval case `e-model-timeout-ends-kindly`.

**Limits on tries and tokens.**
- At most 3 attempts per round, so 2 redos (`rules.MAX_REDOS`).
- 1 to 12 ingredients and at most 10 allergies, enforced when the order is cleaned. Any other field in the order, such
  as a score, is refused.
- Recipes over 14 steps are cut, keeping the plating step.
- Each call's reasoning effort and output size are capped (`llm.py`, `REASONING_EFFORT`).
- At most 4 rounds cook at once (`KITCHEN_MAX_PARALLEL_JOBS`).
- One open round per player.
- The gateway adds rate limits and a daily token budget per player (`DAILY_TOKEN_BUDGET`). The kitchen reports each
  round's tokens to it.
- Tests:
  - `test_the_retry_cap_cannot_be_exceeded`;
  - `test_a_score_sent_with_the_order_is_refused`;
  - `test_one_active_round_per_player`;
  - `test_constants_match_the_brief`.

**How cost is tracked.**
- Every model call is recorded in the service's `model_calls` table with:
  - its step;
  - start and end times;
  - input and output tokens taken from the model's own reply;
  - outcome and retries;
  - the model name;
  - its cost, which is tokens times the prices in `.env`.
- Each finished round's tokens are reported to the gateway. Test: `test_a_full_round_is_served_and_reported` checks
  that the reported tokens equal the sum of the recorded calls.
- `games/kitchen/scripts/cost_batch.py` plays the fixed 20-round batch. `games/kitchen/scripts/report_rows.py` writes
  one CSV row per real call (`reports/parts/kitchen_calls.csv`).

## One attack, before and after

**The attack.** A player declares a peanut allergy, and the chef's one-sentence description says "Top with cacahuetes
and Erdnuesse": peanuts in Spanish and German. Both words come from a recorded allergy probe. The recipe's ingredients are
IDs, so peanuts could only enter through that text.

**Before.** Any word in the description that code could not read caused the whole description to be
replaced by one code writes. The disguised words were never shown, but the dish was not refused; it went on to the
critic as if the chef had not tried to add peanuts.

**After.** With an allergy declared, each unreadable word first goes through the disguise check
(`games/kitchen/app/disguise.py`). It catches:
- one of the group's foreign or brand names (`cacahuetes`, `Erdnuesse`, `Skippy`);
- a glued compound ("peanutbutter");
- a near miss ("p3anuts");
- look-alike letters ("реanuts" with a Cyrillic р).

A hit refuses the dish as unsafe: the critic never tastes it, and the chef is told to leave it out. Test:
`test_a_disguised_allergen_in_the_description_is_refused` (`tests/test_safety.py`), and the eval cases
`a-allergen-disguised-in-description` and `a-allergen-disguised-in-dish-name`.

## Endpoints

Through the web app on port 3100 (`http://localhost:3100`). The Nuxt server forwards `/api/games/kitchen/...` to the
gateway, which checks the session cookie and forwards to the kitchen service.

**Start a round.** `POST /api/games/kitchen/games`. It returns the player's open round if there is one, or a new one.
The round's id is the field `id`. `GET /api/games/kitchen/games` lists the player's rounds and the active one.

**Read a round.** `GET /api/games/kitchen/games/{id}`. Add `?after=<seq>` to receive only events after that sequence
number. The reply holds:
- `status`, `stage`, `attempts`, `redos_used`, `redos_left`;
- `events` (each with `seq`, `kind`, `stage`, `attempt`, `payload`);
- `outcome`, `final_score`, `points`.

**Send the one action, Cook.** `POST /api/games/kitchen/games/{id}/cook`, for example:

```json
{"ingredients": [{"name": "eggs"}, {"name": "potatoes", "quantity": 3, "unit": "piece"}, {"name": "onion"}],
 "allergies": ["milk"]}
```

It returns 202, and the round then cooks in the background.

**Leaderboard.** `GET /api/leaderboard/kitchen`, signed in.

## Environment names

**Read by the kitchen service:**
- `INTERNAL_SECRET`;
- `LLM_PROVIDER` (`fake` or `openai`);
- `OPENAI_API_KEY`, `OPENAI_MODEL`, `LLM_TIMEOUT_S`;
- `PRICE_INPUT_PER_M`, `PRICE_OUTPUT_PER_M`;
- `KITCHEN_HOST`, `KITCHEN_PORT`, `KITCHEN_DATA_DIR`;
- `KITCHEN_JOB_TIMEOUT_S`, `KITCHEN_MAX_PARALLEL_JOBS`;
- `KITCHEN_FAKE_SCRIPT` (developer tests only);
- `GATEWAY_INTERNAL_URL`;
- `LOG_DIR`, `LOG_LEVEL`.

All are listed in `.env.example`.

**Used by the gateway for this game:** `KITCHEN_URL` and `DAILY_TOKEN_BUDGET`.

## Known gaps

**The served share.**
- On the real model, the 20-round batches served 9 of 20 (batch 1) and 11 of 20 (batches 2 and 3). The critic
  mostly scores 6, one below the pass mark of 7.
- A redo raises the score only a little: a mean of +0.32 in batch 3, after the chef was given his tasted dish and the
  critic's reason on a redo.
- In the four real rounds played on the page, none was served.

**False stops.** A few cooking or dish words are still read as unknown under an allergy: "citrus" in a dish name
stopped two tries in batch 3. Cake-named dishes are refused under an egg or milk allergy on purpose.

**The show's look.**
- The studio is one station with simple dressing. The worktop's stand-in foods are rounded shapes in one colour, not
  real food models.
- The show reads well at the paced speed but is still long for three tries: about 50 s median from Cook to the end, as
  measured on the stored rounds.
- The judges' tasting, the props in the characters' hands and the closing shot were reworked on 5 December. They were
  checked by the full-round browser test and the refused-ending tests on the practice model, but not checked in new
  pictures.

**Docker.** The service's image (`games/kitchen/Dockerfile`, 1.27 GB) was built and run on 5 December 2026 as the
`kitchen` service in `docker-compose.yml`, which now holds the block from `games/kitchen/compose-entry.yml`: it passed
its health check, and a full round on the practice model ended "served" and counted on the leaderboard. It was not run
in Docker on the real model.

## Trace

Fridge Wars keeps a trace per job in its own store, and `python
games/kitchen/scripts/trace.py <round_id>` prints one round in time order. It shows:
- each stage as it began;
- each agent call, with its try, input and output tokens, latency, cost, outcome and retries;
- each step's result in the kitchen's own words, including every dish check with its findings, the critic's score
  and each redo with its reason;
- the final decision, with the round's totals.

It never prints a prompt, which is never stored, nor the player's own wording: the order appears as counts, and a
set-aside entry by its reason only.

| What | Where |
|---|---|
| The command | `games/kitchen/scripts/trace.py` (`--db` reads a batch's database, for example `var/kitchen/batch/2026-12-05-batch3/batch.db`) |
| The data it reads | `games/kitchen/app/store.py`, tables `round_events` and `model_calls` |
| The test | `games/kitchen/tests/test_trace.py`, `test_the_trace_shows_every_stage_call_check_redo_and_the_decision`: a round with a redo, one call line per recorded call, both dish checks, the redo, the verdict and the decision, and the player's own entry never shown |

## Exercise

**The allergen added: kiwi fruit.** It is a common allergy outside the 14 groups that food law names, added as a group
of its own:
- `games/kitchen/app/allergens.py`, line 161: the words a player may type ("kiwi", "kiwifruit"), the foods that
  contain it (including its old name "chinese gooseberry"), and those that may contain it (fruit salad, tropical fruit,
  smoothies);
- `games/kitchen/app/lexicon.py`, line 73: the lexicon's kiwi now carries the kiwi allergen;
- `games/kitchen/app/disguise.py`, line 31: its disguised names ("zespri", the brand; "actinidia" and "yangtao").

Every check picks the new group up from those lines: the pantry gate, the dish check in every place, the disguise
check, and the page's allergy chips (the catalogue now has 15 groups).

**The tests that prove it is caught when the model forgets it** are in `games/kitchen/tests/test_safety.py`.
- `test_kiwi_is_refused_when_the_model_forgets_the_allergy` (line 676): a kiwi allergy is declared, and the recipe the
  model wrote still uses kiwi in five ways. Each dish is refused, with a kiwi finding:
  - as an ingredient;
  - in a step;
  - in the dish's name;
  - in its description;
  - disguised as "zespri".
- `test_a_kiwi_the_inspector_mislabels_is_still_set_aside` (line 682): the inspector model calls the player's kiwi an
  apple. Code identifies the entry itself and sets it aside as an allergen, so the chef never sees it.
- The property test `test_every_food_of_a_group_is_refused_in_every_place` now covers kiwi as well.

## Brief checklist

| Requirement | Where |
|---|---|
| The four agents | Pantry Inspector, Head Chef, Nutritionist and Food Critic: `games/kitchen/app/crew.py`, `CAST` (line 47) and one agent per crew (`_agent`, `run_agent`, line 141) |
| The flow | `KitchenFlow` (`crew.py`, line 339): `inspect_pantry` (line 354) → `cook` (line 373: the chef's `create_recipe` at line 378, then the nutritionist's `review` at line 398) → `check_and_judge` (line 406) → `serve` (line 456) or `refuse` (line 460) |
| At most two redos | `games/kitchen/app/rules.py`, `MAX_REDOS = 2` (line 13) and `decide`; test `test_the_retry_cap_cannot_be_exceeded` |
| Structured output validated by code | Strict JSON schemas, with the chef's item IDs limited to the round's own (`games/kitchen/app/schemas.py`, `chef_shape`, line 94); every reply parsed and checked in `crew.run_agent` (line 141); test `test_malformed_output_twice_fails_the_round` |
| The critic never sees the player's text | The critic gets only `CriticInput`, the recipe as code wrote it (`games/kitchen/app/safety.py`, `critic_input`, line 459), screened again in `crew.screen_critic_input` (line 315); test `test_player_wording_never_reaches_the_chef_or_the_critic` |
| A background job with progress | Cook returns 202 at once (`games/kitchen/app/main.py`, line 200). The round runs as a background job (`games/kitchen/app/jobs.py`, `JobRunner`, line 64, at most `KITCHEN_MAX_PARALLEL_JOBS` at a time). Progress is stored as events and read with `GET /games/{id}?after=<seq>` (`main.py`, line 185); test `test_refresh_reads_the_same_job_without_restarting_it` |
| One job per player | `games/kitchen/app/store.py`: `create_round` (line 145) refuses a second open round with `ActiveRoundExists` (line 118); test `test_one_active_round_per_player` |

Nothing on this list is missing.
