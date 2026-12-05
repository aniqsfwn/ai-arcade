"""One game prepared by the agents (ARCHITECTURE section 4): for every round the writer proposes a question, Python
validates, shuffles and splits it, the fact checker judges the public question and answers it independently, Python
compares the two answers (at most two replacements), the host writes the opening lines from the public question, and
each contestant answers the public question in its own fresh session; Python then applies the personality.

The keys are handed back to the caller for the key store and are not kept here. Contestant and host failures fall
back as in ARCHITECTURE section 9: a contestant that fails twice gives no answer; the host's authored lines stand in.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from google.adk.models.base_llm import BaseLlm

from app import contestants as personalities
from app import host as authored
from app.agents import checker, contestant, host, question_writer
from app.agents.models import CURRENT_ROUND
from app.logs import log
from app.models import PublicQuestion
from app.writer import bank_questions, shuffle_and_split

REPLACEMENTS = 2


class PrepareError(Exception):
    pass


@dataclass
class Prepared:
    publics: list[PublicQuestion] = field(default_factory=list)
    keys: list[tuple[int, str, str]] = field(default_factory=list)       # (round, letter, explanation): to the key store
    decisions: list[dict[str, dict]] = field(default_factory=list)
    host: list[dict] = field(default_factory=list)
    replaced: int = 0
    fallbacks: int = 0


CATEGORIES = ("Science", "Geography", "History", "Nature", "Sport", "Art", "Music", "Space", "Food", "Language")


def bank_round(game_id: str, n: int, rounds: int, cast: list[str], profiles: dict[str, dict],
               used: list[str]) -> dict:
    """A round from the practice bank, with no model call: the fall-back when a round's agents fail or their question
    is rejected, so that a game always starts. The practice contestant guesses; the host's lines are authored."""
    spare = [q for q in bank_questions(f"{game_id}:spare", 12) if q["text"] not in used]
    if not spare:
        raise PrepareError("the bank has no unused question left")
    q = spare[0]
    written = shuffle_and_split(q["category"], q["difficulty"], q["text"], q["options"], 0, q["explanation"], game_id, n)
    public = written.public
    picks = {c: personalities.decide(public, c, profiles[c], f"{game_id}:{n}:{c}") for c in cast}
    return {"n": n, "public": public, "key": (n, written.letter, written.explanation),
            "host": authored.opening(public, n, rounds, f"{game_id}:{n}"), "picks": picks, "replaced": 0,
            "fallback": True}


async def prepare_game(game_id: str, rounds: int, cast: list[str], profiles: dict[str, dict],
                       models: dict[str, BaseLlm],
                       on_round: Callable[[dict], Awaitable[None]] | None = None, live_rounds: int = 0) -> Prepared:
    """All rounds are prepared at the same time (each writer gets its own category, so parallel writers do not
    repeat each other); within a round the writer and the fact checker go first, then the host and the contestants
    together. Each round is handed to `on_round` as soon as it is ready, so the caller can show honest progress.
    A round whose question cannot be accepted, whose calls fail (or would pass the call limit), or whose
    question repeats another round's, is taken from the practice bank instead: the game always starts. With
    `live_rounds` set, only that many rounds go to the agents and the rest come from the bank at once."""
    writer = question_writer.make_writer_agent(models["writer"])
    fact_checker = checker.make_checker_agent(models["checker"])
    presenter = host.make_host_agent(models["host"])
    panel = {c: contestant.make_contestant_agent(c, models["contestant"]) for c in cast}
    categories = random.Random(game_id).sample(CATEGORIES, min(rounds, len(CATEGORIES)))
    used: list[str] = []
    lock = asyncio.Lock()
    done: dict[int, dict] = {}

    async def one_round(n: int) -> dict:
        accepted, replaced, avoid = None, 0, []
        for _ in range(1 + REPLACEMENTS):
            try:
                written = await question_writer.write(writer, game_id, n, rounds, avoid, categories[(n - 1) % len(categories)])
                verdict = await checker.check(fact_checker, written.public)
            except ValueError:
                continue
            if checker.accepts(verdict, written.letter):
                accepted = written
                break
            avoid = [*avoid, written.public.text]
            replaced += 1
        if accepted is None:
            raise PrepareError(f"no acceptable question for round {n}")
        public, key = accepted.public, (n, accepted.letter, accepted.explanation)
        del accepted

        async def lines() -> dict:
            try:
                return (await host.opening(presenter, public, n, rounds)).model_dump()
            except ValueError:
                return authored.opening(public, n, rounds, f"{game_id}:{n}")

        async def pick(c: str) -> dict:
            for _ in range(2):  # the contestant alone is asked once more with the same input
                try:
                    reply = await contestant.answer(panel[c], public)
                    return personalities.apply_personality(reply.model_dump(), public, c, profiles[c], f"{game_id}:{n}:{c}")
                except ValueError:
                    continue
            return {"pick": "A", "confidence": 0.0, "think_s": 999.0, "line": ""}  # no answer: past any buzzer

        spoken, *picks = await asyncio.gather(lines(), *(pick(c) for c in cast))
        return {"n": n, "public": public, "key": key, "host": spoken, "picks": dict(zip(cast, picks, strict=True)),
                "replaced": replaced, "fallback": False}

    async def round_or_bank(n: int) -> None:
        CURRENT_ROUND.set(n)  # this round's own task: its calls are recorded under round n
        try:
            if live_rounds and n > live_rounds:
                raise PrepareError("past the live rounds")
            item = await one_round(n)
        except Exception as failure:  # noqa: BLE001  (a rejected question, a failed call, the allowance used up)
            log.warning("round from the bank", extra={"event": "prepare", "kind": "fallback", "round": n,
                                                     "reason": type(failure).__name__})
            item = None
        async with lock:
            if item is None or item["public"].text in used:
                item = bank_round(game_id, n, rounds, cast, profiles, used)
            used.append(item["public"].text)
            done[n] = item
            if on_round:
                await on_round(item)

    await asyncio.gather(*(round_or_bank(n) for n in range(1, rounds + 1)))
    out = Prepared()
    for n in range(1, rounds + 1):
        item = done[n]
        out.publics.append(item["public"])
        out.keys.append(item["key"])
        out.host.append(item["host"])
        out.decisions.append(item["picks"])
        out.replaced += item["replaced"]
        out.fallbacks += int(item["fallback"])
    return out
