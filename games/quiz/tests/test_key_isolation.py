"""The answer key lives only in keys.db, read only by app.scoring. No response shows it before its round is locked,
the game store and the logs never hold it before then, and the contestants' code cannot reach it."""

from __future__ import annotations

import ast
import json
import re
import logging
import subprocess
import sys
from pathlib import Path

import pytest

from app.models import PublicQuestion
from tests.conftest import answer, keys_of, new_game, open_round

APP_DIR = Path(__file__).resolve().parents[1] / "app"
QUIZ_DIR = APP_DIR.parent


def _imports(module: str) -> set[str]:
    """The app modules a module imports, directly or through other app modules (static, from the source)."""
    seen: set[str] = set()
    todo = [module]
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        path = APP_DIR / f"{name.removeprefix('app.').replace('.', '/')}.py"
        if not path.exists():
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app"):
                todo.append(node.module)
                todo.extend(f"{node.module}.{a.name}" for a in node.names
                            if (APP_DIR / f"{a.name}.py").exists() and node.module == "app")
            elif isinstance(node, ast.Import):
                todo.extend(a.name for a in node.names if a.name.startswith("app"))
    return seen - {module}


FORBIDDEN_FOR_CONTESTANTS = {"app.secret_store", "app.scoring", "app.writer", "app.flow", "app.main", "app.store",
                             "app.view", "app.config", "app.agents.question_writer", "app.agents.practice_writer",
                             "app.agents.checker", "app.agents.practice_checker", "app.agents.models",
                             "app.agents.pipeline"}
CONTESTANT_SIDE = ("app.contestants", "app.agents.contestant", "app.agents.practice_contestant")
FORBIDDEN_NAMES = {"open", "sqlite3", "os", "pathlib", "Path", "io", "importlib", "__import__", "eval", "exec",
                   "compile", "globals", "vars", "subprocess", "shutil", "builtins", "sys"}


@pytest.mark.parametrize("module", CONTESTANT_SIDE)
def test_the_contestant_side_cannot_reach_the_key(module):
    reached = _imports(module)
    assert not reached & FORBIDDEN_FOR_CONTESTANTS, reached & FORBIDDEN_FOR_CONTESTANTS
    path = APP_DIR / f"{module.removeprefix('app.').replace('.', '/')}.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not used & FORBIDDEN_NAMES, used & FORBIDDEN_NAMES
    code = "".join(line for line in path.read_text(encoding="utf-8").splitlines(keepends=True)
                   if not line.lstrip().startswith("#"))
    assert "bank" not in code.split('"""', 2)[-1].lower()     # past the module's docstring, no mention of the bank


def test_importing_the_contestants_loads_nothing_that_holds_the_key():
    code = ("import sys; import app.contestants; "
            "print(sorted(m for m in sys.modules if m == 'app' or m.startswith('app.')))")
    out = subprocess.run([sys.executable, "-c", code], cwd=QUIZ_DIR, capture_output=True, text=True, check=True)
    assert json.loads(out.stdout.replace("'", '"')) == ["app", "app.contestants", "app.models"]


def test_the_detector_itself_catches_a_contestant_that_reaches_for_the_key(tmp_path, monkeypatch):
    """Guards the guard: a planted module that imports scoring must be flagged by the same walk."""
    planted = APP_DIR / "_planted_contestant_probe.py"
    planted.write_text("from app import scoring\n", encoding="utf-8")
    try:
        assert "app.scoring" in _imports("app._planted_contestant_probe")
    finally:
        planted.unlink()


def test_the_practice_contestant_is_right_about_one_time_in_four():
    """With no knowledge and no key, Pip's accuracy over many games sits near chance (25 %). A leak of the key into
    his path would push it far up (the required leak exercise shows exactly that jump)."""
    from app import contestants, writer
    from app.profiles import PROFILES

    right = total = 0
    for g in range(300):
        game_id = f"chance{g:010d}"
        for n, written in enumerate(writer.write_game(game_id, 5), 1):
            pick = contestants.decide(written.public, "rookie", PROFILES["rookie"], f"{game_id}:{n}:rookie")["pick"]
            right += pick == written.letter
            total += 1
    assert 0.18 < right / total < 0.33


def test_contestants_take_the_public_question_only():
    from app import contestants
    from app.profiles import PROFILES

    assert set(PublicQuestion.model_fields) == {"category", "difficulty", "text", "options"}
    with pytest.raises(ValueError):
        PublicQuestion(category="x", difficulty="easy", text="t", options=("a", "b", "c", "d"), letter="A")
    with pytest.raises(TypeError):
        contestants.decide({"text": "t", "options": ["a", "b", "c", "d"], "letter": "A"}, "rookie",
                           PROFILES["rookie"], "s")


def test_only_scoring_reads_the_key_file():
    readers = []
    for path in APP_DIR.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if ("key_file(" in text or "keys.db" in text) and path.name not in ("secret_store.py", "scoring.py"):
            readers.append(path.name)
        if "_read_key" in text and path.name != "scoring.py":
            readers.append(path.name)
        if "FROM keys" in text and path.name != "scoring.py" and "DELETE FROM keys" not in text:
            readers.append(path.name)
    assert readers == []
    assert "SELECT" not in (APP_DIR / "secret_store.py").read_text(encoding="utf-8")
    assert _imports("app.secret_store") == set() or _imports("app.secret_store") <= {"app.config"}


BANK_SIDE = {"writer.py", "practice_writer.py", "practice_checker.py", "question_writer.py", "pipeline.py"}


def test_only_the_writer_side_reads_the_bank():
    """The bank holds every answer. Only the practice writer and the fact checker's practice model, the writer's own
    helpers and the pipeline (whose fall-back rounds come from the bank) may reach it; nothing on the contestants'
    side, the host's or the game's."""
    users = set()
    for path in APP_DIR.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "bank.json" in text or re.search(r"^\s*from app\.writer import|^\s*from app import .*writer", text, re.M):
            users.add(path.name)
    assert users <= BANK_SIDE, users - BANK_SIDE
    assert "models.py" not in users  # the model chooser builds the practice models but holds no bank access itself


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


def test_no_response_store_or_log_shows_a_key_before_its_round_locks(client, clock, settings):
    from app.logs import JsonFormatter

    capture = _Capture()
    capture.setFormatter(JsonFormatter())
    logger = logging.getLogger("quiz")
    logger.addHandler(capture)
    logger.setLevel("INFO")
    try:
        view = new_game(client)
        gid = view["id"]
        keys = keys_of(settings, gid)
        explanations = [e for _, e in keys.values()]
        replies: list[tuple[int, str]] = [(0, json.dumps(view))]      # (rounds locked so far, response text)
        raw_store = Path(settings.quiz_data_dir, "games.db").read_bytes()
        assert not any(e.encode() in raw_store for e in explanations)
        for n in range(1, settings.quiz_rounds + 1):
            replies.append((n - 1, json.dumps(open_round(client, gid, n))))
            clock.advance(settings.quiz_intro_seconds + 1)
            replies.append((n - 1, client.get(f"/games/{gid}").text))
            reply = answer(client, gid, n, "A")
            replies.append((n - 1, reply.text))
            assert reply.status_code == 200
            state_round = client.app.state.store.load(gid)["rounds"][n - 1]
            locked_already = state_round["status"] == "locked"
            if not locked_already:
                round_view = json.loads(reply.text)["rounds"][n - 1]
                assert "result" not in round_view and "correct" not in json.dumps(round_view)
                assert set(round_view["contestants"]["rookie"]) == {"submitted", "line"}
            clock.advance(settings.quiz_round_seconds + 1)
            replies.append((n, client.get(f"/games/{gid}").text))
        for locked, text in replies:
            for m in range(locked + 1, settings.quiz_rounds + 1):   # rounds not yet locked at that response
                assert keys[m][1] not in text
                round_view = next((r for r in json.loads(text).get("rounds", []) if r["n"] == m), None)
                if round_view:
                    assert "result" not in round_view
        logs = "\n".join(capture.lines)
        assert not any(e in logs for e in explanations)
    finally:
        logger.removeHandler(capture)


def test_a_lock_in_line_that_names_the_pick_is_replaced():
    """Shown before the reveal, a contestant's line must not say what they picked (a real model's first reply did)."""
    from app.contestants import apply_personality, gives_away
    from app.profiles import PROFILES

    q = PublicQuestion(category="Nature", difficulty="easy", text="How many legs does a spider have?",
                       options=("Six", "Eight", "Ten", "Twelve"))
    assert gives_away("I'm pretty sure spiders have eight legs!", q)
    assert gives_away("Going with B!", q)
    assert not gives_away("Ooh, I know this one! Locking it in!", q)
    decision = apply_personality({"pick": "B", "second": "A", "confidence": 0.99,
                                  "line": "I'm pretty sure spiders have eight legs!"}, q, "rookie", PROFILES["rookie"], "s")
    assert "eight" not in decision["line"].lower() and decision["line"]
    numbers = PublicQuestion(category="Maths", difficulty="medium", text="What is the smallest prime number?",
                             options=("2", "1", "3", "0"))
    assert gives_away("It has to be 2.", numbers) and not gives_away("Numbers! My favourite!", numbers)
