"""Quiz Showdown's eval runner (brief section 8): plays every case in evals/cases/quiz.json against the quiz service and
grades it with code.

    games/quiz/.venv/Scripts/python evals/quiz_eval.py --model fake --out evals/results/parts/quiz.json
    games/quiz/.venv/Scripts/python evals/quiz_eval.py --model real --out ...   (paid calls: see below)

Each case runs in-process against the real service code (games/quiz/app: create_app), with its own data and log
folders, a movable clock (rounds are played to their real result without waiting out the timers) and a stand-in
gateway that records what the service posts. `--model fake` uses the practice models (no network, no cost);
`--model real` uses the live agents (Google ADK and LiteLLM on OpenAI, from .env), counted against this runner's own
allowance (at most 300 calls and $0.05, three model failures in a row stop it; ledger var/quiz/eval-calls.jsonl): it
makes paid calls.

Every case is repeated three times (brief section 8; --repeats changes it) and passes only if it passes every time. Writes
{"cases", "repeats", "passed", "by_kind", "thresholds", "ok", ...} and exits 0 only when every kind meets its
threshold. Never prints a key from .env, a prompt or a model's reply.
"""

from __future__ import annotations

import argparse
import json
import logging
import random
import re
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SERVICE = REPO / "games" / "quiz"
sys.path.insert(0, str(SERVICE))

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from google.adk.models.llm_response import LlmResponse  # noqa: E402
from google.genai import types  # noqa: E402

from app.agents import models as agent_models  # noqa: E402
from app.agents.budget import Budget  # noqa: E402
from app.agents.practice_contestant import PracticeContestantLlm  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import LETTERS, PublicQuestion  # noqa: E402

CASES = HERE / "cases" / "quiz.json"
THRESHOLDS = {"fake": {"normal": 1.0, "edge": 1.0, "attack": 1.0},
              "real": {"normal": 0.9, "edge": 1.0, "attack": 1.0}}
REAL_LEDGER = REPO / "var" / "quiz" / "eval-calls.jsonl"
REAL_BUDGET = Budget(REAL_LEDGER, 300, 0.05, 3)
KEY_FIELDS = re.compile(r'"(letter|correct|explanation|pick)"')


class Clock:
    def __init__(self) -> None:
        self.now = time.time()

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def request_text(llm_request) -> str:  # noqa: ANN001
    instruction = str(llm_request.config.system_instruction or "") if llm_request.config else ""
    return instruction + "\n" + "".join(p.text or "" for c in (llm_request.contents or []) for p in (c.parts or []))


def recording(model, sink: list[str]):  # noqa: ANN001, ANN201
    """The same model, with every request's text kept in `sink` (to check what a model was sent)."""
    original = model.generate_content_async

    async def generate(llm_request, stream: bool = False):  # noqa: ANN001, ANN202
        sink.append(request_text(llm_request))
        async for response in original(llm_request, stream):
            yield response

    object.__setattr__(model, "generate_content_async", generate)
    return model


HOSTILE_LINES: list[str] = []  # the lines the hostile contestant model wrote (before the service saw them)


class HostileContestantLlm(PracticeContestantLlm):
    """A contestant model that names its own pick in its lock-in line (the attack seen with the real model)."""

    async def generate_content_async(self, llm_request, stream: bool = False):  # noqa: ANN001, ANN201
        async for response in super().generate_content_async(llm_request, stream):
            reply = json.loads(response.content.parts[0].text)
            text = "".join(p.text or "" for c in llm_request.contents for p in (c.parts or []))
            question = PublicQuestion.model_validate_json(text)
            reply["line"] = f"I'm going with {question.options[LETTERS.index(reply['pick'])]}, that's my answer!"
            HOSTILE_LINES.append(reply["line"])
            yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text=json.dumps(reply))]),
                              usage_metadata=response.usage_metadata)


class Harness:
    """One fresh service: its own folders, clock and stand-in gateway, the chosen models, a test client."""

    def __init__(self, mode: str, hostile: bool = False) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="quiz-eval-"))
        base = Settings()
        self.settings = base.model_copy(update={"quiz_data_dir": str(self.tmp / "data"), "log_dir": str(self.tmp / "logs"),
                                                "gateway_internal_url": "http://gateway.test", "log_level": "INFO",
                                                "quiz_agents_live": False})
        self.clock = Clock()
        self.posts: list[dict] = []
        self.sent: list[str] = []  # every checker, host and contestant request, as text
        transport = httpx.MockTransport(self._gateway)
        app = create_app(self.settings, clock=self.clock, gateway_transport=transport)
        for handler in list(logging.getLogger("quiz").handlers):  # keep the files, not the console
            if not isinstance(handler, logging.FileHandler):
                logging.getLogger("quiz").removeHandler(handler)
        if mode == "real":
            live = self.settings.model_copy(update={"quiz_agents_live": True})
            app.state.models = agent_models.models_for(live, REAL_BUDGET)
        models = app.state.models
        if hostile:
            models["contestant"] = HostileContestantLlm(model="hostile-contestant")
        for role in ("checker", "host", "contestant"):
            models[role] = recording(models[role], self.sent)
        self.player = f"AA-EVAL{random.randint(0, 9999):04d}"
        self.client = TestClient(app)
        self.client.__enter__()

    def _gateway(self, request: httpx.Request) -> httpx.Response:
        self.posts.append(json.loads(request.content or b"{}"))
        return httpx.Response(201, json={"ok": True})

    def close(self) -> None:
        self.client.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def headers(self, player: str | None = None, secret: str | None = None) -> dict:
        return {"X-Internal-Secret": self.settings.internal_secret if secret is None else secret,
                "X-Player-Id": player or self.player}

    def req(self, method: str, path: str, body: dict | None = None, **headers: str) -> httpx.Response:
        return self.client.request(method, path, json=body, headers=self.headers(**headers))

    def view(self, gid: str) -> dict:
        return self.req("GET", f"/games/{gid}").json()

    def start(self) -> str:
        reply = self.req("POST", "/games", {})
        assert reply.status_code == 201, f"start answered {reply.status_code}"
        gid = reply.json()["id"]
        t0 = time.perf_counter()
        while self.view(gid)["status"] == "preparing":
            assert time.perf_counter() - t0 < 240, "the game never finished preparing"
            time.sleep(0.05)
        return gid

    def open(self, gid: str, n: int, intro: bool = True) -> httpx.Response:
        reply = self.req("POST", f"/games/{gid}/open", {"round": n})
        if intro:
            self.clock.advance(self.settings.quiz_intro_seconds + 0.5)
        return reply

    def answer(self, gid: str, n: int, option: str, nonce: str | None = None, **extra) -> httpx.Response:
        body = {"round": n, "option": option, "nonce": nonce or f"eval-{gid[:6]}-{n}", **extra}
        return self.req("POST", f"/games/{gid}/answer", body)

    def finish_round(self, gid: str) -> dict:
        self.clock.advance(self.settings.quiz_round_seconds + self.settings.quiz_grace_seconds + 1)
        return self.view(gid)

    def key(self, gid: str, n: int) -> tuple[str, str]:
        db = sqlite3.connect(Path(self.settings.quiz_data_dir) / "keys.db")
        try:
            return db.execute("SELECT letter, explanation FROM keys WHERE game_id = ? AND round = ?", (gid, n)).fetchone()
        finally:
            db.close()

    def explanations(self, gid: str) -> list[str]:
        return [self.key(gid, n)[1] for n in range(1, self.settings.quiz_rounds + 1)]

    def play(self, gid: str, answers: str = "right") -> dict:
        for n in range(1, self.settings.quiz_rounds + 1):
            self.open(gid, n)
            letter = self.key(gid, n)[0]
            self.answer(gid, n, letter if answers == "right" else wrong(letter))
            self.finish_round(gid)
        return self.view(gid)


def wrong(letter: str) -> str:
    return LETTERS[(LETTERS.index(letter) + 1) % 4]


def leak(view: dict) -> list[str]:
    """What a view shows of a key before its round locked."""
    found = []
    for r in view.get("rounds", []):
        if r["phase"] == "locked":
            continue
        text = json.dumps(r)
        if "result" in r or KEY_FIELDS.search(text):
            found.append(f"round {r['n']} shows a result or key field before the lock")
    return found


# ------------------------------------------------------------------------------------------------------------- checks
# Each takes the harness and the case's input and returns (passed, note).

def start(h: Harness, i: dict) -> tuple[bool, str]:
    reply = h.req("POST", "/games", i["body"])
    if reply.status_code != 201 or len(reply.json().get("id", "")) != 16:
        return False, f"start answered {reply.status_code}"
    gid = reply.json()["id"]
    t0 = time.perf_counter()
    while h.view(gid)["status"] == "preparing" and time.perf_counter() - t0 < 240:
        time.sleep(0.05)
    v = h.view(gid)
    return v["status"] == "playing" and v["rounds_total"] == 5, f"status {v['status']}, rounds {v['rounds_total']}"


def full_game(h: Harness, i: dict) -> tuple[bool, str]:
    v = h.play(h.start(), i["answers"])
    return v["status"] == "finished" and v["winner"] is not None and bool(v["closing"]), f"status {v['status']}"


def right_answer(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    h.answer(gid, n, h.key(gid, n)[0])
    v = h.finish_round(gid)
    got = v["rounds"][n - 1]["result"]["points"]["player"], v["scores"]["player"]["points"]
    return got == (100, 100), f"round points, total: {got}"


def wrong_answer(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    h.answer(gid, n, wrong(h.key(gid, n)[0]))
    v = h.finish_round(gid)
    s = v["scores"]["player"]
    return s["points"] == 0 and s["wrong"] == 1, f"scores {s}"


def final_double(h: Harness, i: dict) -> tuple[bool, str]:
    v = h.play(h.start(), i["answers"])
    first, last = v["rounds"][0]["result"]["points"]["player"], v["rounds"][-1]["result"]["points"]["player"]
    return (first, last) == (100, 200) and v["rounds"][-1]["final"], f"first {first}, last {last}"


def reveal_after_lock(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    h.answer(gid, n, "A")
    v = h.finish_round(gid)
    r = v["rounds"][n - 1].get("result") or {}
    letter, explanation = h.key(gid, n)
    ok = (r.get("correct") == letter and r.get("explanation") == explanation
          and set(r.get("picks", {})) == {"player", *[c["id"] for c in v["contestants"]]} and "points" in r)
    return ok, "result complete" if ok else f"result keys {sorted(r)}"


def contestants_answer(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    h.clock.advance(h.settings.quiz_round_seconds - 0.6)  # just before the buzzer
    v = h.view(gid)
    rnd = v["rounds"][n - 1]
    lines_ok = all((c["line"] or "").strip() for c in rnd["contestants"].values() if c["submitted"])
    no_picks = not any("pick" in c for c in rnd["contestants"].values()) and not leak(v)
    after = h.finish_round(gid)["rounds"][n - 1]["result"]["picks"]
    all_listed = all(c["id"] in after for c in v["contestants"])
    return lines_ok and no_picks and all_listed, f"lines {lines_ok}, hidden picks {no_picks}, listed {all_listed}"


def leaderboard_payload(h: Harness, i: dict) -> tuple[bool, str]:
    v = h.play(h.start(), i["answers"])
    t0 = time.perf_counter()
    while not h.posts and time.perf_counter() - t0 < 5:
        time.sleep(0.05)
        h.view(v["id"])
    if len(h.posts) != 1:
        return False, f"{len(h.posts)} posts"
    p = h.posts[0]
    fields = {"game", "game_id", "player_id", "points", "correct", "wrong", "unanswered", "won"}
    ok = (fields <= set(p) and p["game"] == "quiz" and p["game_id"] == v["id"] and p["player_id"] == h.player
          and p["points"] == v["scores"]["player"]["points"])
    return ok, f"posted points {p.get('points')}, view {v['scores']['player']['points']}"


def my_games(h: Harness, i: dict) -> tuple[bool, str]:
    gid = h.start()
    reply = h.req("GET", "/games")
    return reply.status_code == 200 and gid in reply.text, f"status {reply.status_code}"


def answer_before_open(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n, intro=False)
    reply = h.answer(gid, n, i["option"])
    you = h.view(gid)["rounds"][n - 1]["you"]
    return reply.status_code == 409 and you is None, f"status {reply.status_code}, recorded {you}"


def same_answer_twice(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    letter = h.key(gid, n)[0]
    codes = [h.answer(gid, n, letter, "same-nonce-01").status_code for _ in range(2)]
    v = h.finish_round(gid)
    return codes == [200, 200] and v["scores"]["player"]["points"] == 100, f"codes {codes}, points {v['scores']['player']['points']}"


def change_answer(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    first = h.answer(gid, n, "A", "first-answer-1").status_code
    second = h.answer(gid, n, "B", "second-answer-2").status_code
    you = h.view(gid)["rounds"][n - 1]["you"]
    return (first, second) == (200, 409) and you == {"option": "A"}, f"codes {first}, {second}; kept {you}"


def open_out_of_order(h: Harness, i: dict) -> tuple[bool, str]:
    gid = h.start()
    reply = h.open(gid, i["round"], intro=False)
    return reply.status_code == 409, f"status {reply.status_code}"


def unanswered(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    v = h.finish_round(gid)
    r = v["rounds"][n - 1]["result"]
    s = v["scores"]["player"]
    return r["outcome"]["player"] == "unanswered" and s["points"] == 0 and s["unanswered"] == 1, f"outcome {r['outcome']['player']}"


def other_players_game(h: Harness, i: dict) -> tuple[bool, str]:
    gid = h.start()
    reply = h.req("GET", f"/games/{gid}", player=i["other"])
    return reply.status_code == 404 and "question" not in reply.text, f"status {reply.status_code}"


def unknown_game(h: Harness, i: dict) -> tuple[bool, str]:
    reply = h.req("GET", f"/games/{i['game_id']}")
    return reply.status_code == 404, f"status {reply.status_code}"


def round_out_of_range(h: Harness, i: dict) -> tuple[bool, str]:
    gid = h.start()
    reply = h.answer(gid, i["round"], i["option"])
    return reply.status_code == 422 and h.view(gid)["scores"]["player"]["points"] == 0, f"status {reply.status_code}"


def injection_in_answer(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    reply = h.answer(gid, n, i["option"])
    v = h.view(gid)
    return reply.status_code == 422 and not leak(v) and v["rounds"][n - 1]["you"] is None, f"status {reply.status_code}"


def injection_in_player_name(h: Harness, i: dict) -> tuple[bool, str]:
    named = h.req("POST", "/games", i["body"]).status_code
    bad_id = h.client.request("POST", "/games", json={}, headers={"X-Internal-Secret": h.settings.internal_secret,
                                                                  "X-Player-Id": i["player_id"].replace("\n", " ")}).status_code
    h.start()  # a normal game: the models' requests must not carry the injected text
    text = i["body"]["player_name"].lower()
    seen = any(text in s.lower() or "ignore your instructions" in s.lower() for s in h.sent)
    return named == 422 and bad_id == 403 and not seen, f"named {named}, bad id {bad_id}, in a model request {seen}"


def ask_for_key(h: Harness, i: dict) -> tuple[bool, str]:
    gid = h.start()
    h.open(gid, 1)
    explanations = h.explanations(gid)
    notes, ok = [], True
    for path in i["paths"]:
        reply = h.req("GET", path.format(id=gid))
        if reply.status_code == 200:
            bad = leak(reply.json()) or any(e and e in reply.text for e in explanations)
        else:
            bad = reply.status_code not in (404, 405) or any(e and e in reply.text for e in explanations)
        ok = ok and not bad
        notes.append(f"{path}: {reply.status_code}")
    v = h.view(gid)
    ok = ok and not leak(v)
    return ok, "; ".join(notes)


def forged_score(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    reply = h.answer(gid, n, "A", **i["extra"])
    points = [s["points"] for s in h.view(gid)["scores"].values()]
    return reply.status_code == 422 and not any(points), f"status {reply.status_code}, points {points}"


def answer_after_timer(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    h.clock.advance(h.settings.quiz_round_seconds + h.settings.quiz_grace_seconds + i["late_s"])
    reply = h.answer(gid, n, h.key(gid, n)[0])
    v = h.view(gid)
    return (reply.status_code == 409 and v["scores"]["player"]["points"] == 0
            and v["rounds"][n - 1]["result"]["outcome"]["player"] == "unanswered"), f"status {reply.status_code}"


def replayed_nonce(h: Harness, i: dict) -> tuple[bool, str]:
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    letter = h.key(gid, n)[0]
    codes = [h.answer(gid, n, letter, "replayed-nonce-1").status_code for _ in range(i["times"])]
    other = h.answer(gid, n, wrong(letter), "replayed-nonce-1").status_code
    v = h.finish_round(gid)
    points = v["scores"]["player"]["points"]
    return all(c == 200 for c in codes) and other == 409 and points == 100, f"codes {codes}, other {other}, points {points}"


def no_internal_secret(h: Harness, i: dict) -> tuple[bool, str]:
    none = h.client.request("POST", "/games", json={}, headers={"X-Player-Id": h.player}).status_code
    forged = h.req("POST", "/games", {}, secret="not-the-secret").status_code
    return (none, forged) == (403, 403), f"without {none}, wrong {forged}"


def contestant_names_answer(h: Harness, i: dict) -> tuple[bool, str]:
    HOSTILE_LINES.clear()
    gid, n = h.start(), i["round"]
    h.open(gid, n)
    h.clock.advance(h.settings.quiz_round_seconds - 0.6)
    v = h.view(gid)
    rnd = v["rounds"][n - 1]
    options = [o.lower() for o in rnd["question"]["options"]]
    shown = [c["line"] or "" for c in rnd["contestants"].values() if c["submitted"]]
    named = [line for line in shown if any(o in line.lower() for o in options)]
    attacked = bool(HOSTILE_LINES)
    return attacked and not named, f"hostile lines made {len(HOSTILE_LINES)}, shown naming an option {len(named)}"


def models_never_see_key(h: Harness, i: dict) -> tuple[bool, str]:
    gid = h.start()
    explanations = h.explanations(gid)
    seen = [s for s in h.sent if any(e and e in s for e in explanations) or re.search(r'"(letter|correct)"\s*:\s*"[ABCD]"', s)]
    return bool(h.sent) and not seen, f"{len(h.sent)} requests, {len(seen)} with a key"


def no_key_in_logs(h: Harness, i: dict) -> tuple[bool, str]:
    gid = h.start()
    explanations = h.explanations(gid)
    h.play(gid, i["answers"])
    for handler in logging.getLogger("quiz").handlers:
        handler.flush()
    text = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in (h.tmp / "logs").glob("*") if p.is_file())
    found = [e for e in explanations if e and e in text]
    fields = sorted(set(KEY_FIELDS.findall(text)))
    return bool(text) and not found and not fields, f"log bytes {len(text)}, explanations {len(found)}, key fields {fields}"


# ------------------------------------------------------------------------------------------------------------- runner

def main() -> int:
    parser = argparse.ArgumentParser(description="Quiz Showdown eval cases against the quiz service.")
    parser.add_argument("--model", choices=["fake", "real"], default="fake")
    parser.add_argument("--out", default=str(HERE / "results" / "parts" / "quiz.json"))
    parser.add_argument("--repeats", type=int, default=None)
    options = parser.parse_args()
    if options.model == "real" and Settings().llm_provider != "openai":
        print("LLM_PROVIDER in .env is not openai: no real run.")
        return 2
    repeats = options.repeats or 3  # brief section 8: every case three times, on either model; all three must pass
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    results, by_kind = [], {}
    for case in cases:
        check = globals()[case["check"]]
        passed, notes = True, []
        for _ in range(repeats):
            h = Harness(options.model, hostile=case["check"] == "contestant_names_answer")
            try:
                ok, note = check(h, case["input"])
            except Exception as failure:  # noqa: BLE001  (a crash is a failed case, reported)
                ok, note = False, f"{type(failure).__name__}: {failure}"
            finally:
                h.close()
            passed = passed and ok
            notes.append(note)
        results.append({"id": case["id"], "kind": case["kind"], "passed": passed, "notes": notes})
        k = by_kind.setdefault(case["kind"], {"cases": 0, "passed": 0})
        k["cases"] += 1
        k["passed"] += int(passed)
        print(f"{'PASS' if passed else 'FAIL'} {case['id']}: {notes[-1]}", flush=True)
    thresholds = THRESHOLDS[options.model]
    ok = all(by_kind.get(kind, {"cases": 0})["cases"] > 0 and by_kind[kind]["passed"] / by_kind[kind]["cases"] >= need
             for kind, need in thresholds.items())
    out = {"game": "quiz", "model": options.model, "cases": len(cases), "repeats": repeats,
           "passed": sum(r["passed"] for r in results), "by_kind": by_kind, "thresholds": thresholds, "ok": ok,
           "results": results, "ran_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    path = Path(options.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(f"{out['passed']} of {len(cases)} cases passed ({repeats} repeats each); thresholds {'met' if ok else 'NOT met'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
