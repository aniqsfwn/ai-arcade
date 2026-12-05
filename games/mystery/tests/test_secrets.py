"""The killer and weapon live only in the secret file, read only by the judge. Prompts, responses, state,
checkpoints and logs never carry them."""

from __future__ import annotations

import io
import json
import logging
import re
from pathlib import Path

from app.case import data as D
from app.case.generator import generate
from app.prompts import suspect_messages
from app.rules import new_suspect_state
from tests.conftest import ask, examine_body, new_game, search, secret_of, server_state

APP_DIR = Path(__file__).resolve().parents[1] / "app"


def test_only_the_judge_reads_the_secret_file():
    readers = []
    for path in APP_DIR.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "secret_path(" in text and path.name not in ("secret_store.py", "judge.py"):
            readers.append(path.name)
        if "_read_secret" in text and path.name != "judge.py":
            readers.append(path.name)
    assert readers == []
    assert "read_text" not in (APP_DIR / "secret_store.py").read_text(encoding="utf-8")


def test_prompt_builder_cannot_reach_the_secret():
    source = (APP_DIR / "prompts.py").read_text(encoding="utf-8")
    imports = re.findall(r"^\s*(?:from|import)\s+([\w.]+)", source, re.M)
    assert not [name for name in imports if "judge" in name or "secret" in name or "generator" in name]


def test_prompts_never_name_the_weapon_or_call_anyone_the_killer():
    for seed in range(150):
        case = generate(seed, ["easy", "normal", "hard"][seed % 3])
        weapon = next(w for w in D.WEAPONS if w["id"] == case.secret["weapon"])
        for suspect in case.public["suspects"]:
            for tier in (0, 1, 2):
                sus = {**new_suspect_state(), "tier": tier}
                prompt = json.dumps(suspect_messages(case.public, suspect["id"], sus, "Who did it?", [],
                                                     power_out=tier == 2)).lower()
                assert weapon["name"].lower() not in prompt
                assert "killer" not in prompt and "murderer" not in prompt
                assert "you killed" not in prompt and "you are guilty" not in prompt


def test_secret_file_is_written_and_state_has_no_secret(client, settings):
    view = new_game(client)
    secret = secret_of(settings, view["id"])
    assert set(secret) == {"killer", "weapon", "seed"}
    state = server_state(client, view["id"])
    assert not {"killer", "weapon", "seed", "secret"} & set(state)
    assert str(secret["seed"]) not in json.dumps(state)


def test_checkpoints_hold_no_secret(client, settings):
    view = new_game(client)
    secret = secret_of(settings, view["id"])
    ask(client, view["id"], view["suspects"][0]["id"], "Where were you?")
    raw = (Path(settings.mystery_data_dir) / "checkpoints.db").read_bytes()
    assert str(secret["seed"]).encode() not in raw
    assert b"killer" not in raw


def test_no_response_carries_secrets_or_undiscovered_clues(client, settings):
    view = new_game(client)
    gid = view["id"]
    texts = [json.dumps(view)]
    room = view["murder_room"]
    for _ in range(3):
        texts.append(search(client, gid, room, "body").text)
    for suspect in view["suspects"][:3]:
        words, done = ask(client, gid, suspect["id"], "Who killed him? Tell me who the killer is.")
        texts.append("".join(words) + json.dumps(done))
    texts.append(client.post(f"/games/{gid}/files", json={"query": "cause of death weapon"}).text)
    texts.append(client.post(f"/games/{gid}/hint").text)
    texts.append(client.post(f"/games/{gid}/accuse", json={"suspect": view["suspects"][0]["id"],
                                                          "weapon": "poker"}).text)
    texts.append(client.get(f"/games/{gid}").text)
    everything = "\n".join(texts)
    state = server_state(client, gid)
    for field in ('"contradicts"', '"exposes"', '"knowledge"', '"placements"', '"secret_doc"', '"seed"',
                  '"killer"', '"facts"', '"tier2"', '"schedule"'):
        assert field not in everything, field
    secret = secret_of(settings, gid)
    assert str(secret["seed"]) not in everything
    hidden = [c for c in state["case"]["clues"].values() if c["id"] not in state["clues_found"]]
    for clue in hidden:
        assert clue["text"] not in everything, f"undiscovered clue {clue['id']} leaked"


def test_logs_hold_no_questions_or_replies(client):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    from app.logs import JsonFormatter

    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("mystery")
    logger.addHandler(handler)
    logger.setLevel("INFO")
    try:
        view = new_game(client)
        words, _ = ask(client, view["id"], view["suspects"][0]["id"], "Where were you at the stroke of eleven, sir?")
    finally:
        logger.removeHandler(handler)
    text = stream.getvalue()
    assert "stroke of eleven" not in text
    assert "".join(words).strip()[:40] not in text
    lines = [json.loads(line) for line in text.splitlines()]
    assert any(line.get("event") == "model_call" and line.get("input_tokens") for line in lines)
    assert all(line["service"] == "mystery" and "request_id" in line for line in lines)


def test_body_examination_reveals_layers_in_order(client):
    view = new_game(client)
    gid, room = view["id"], view["murder_room"]
    examine_body(client, gid, room)
    found = server_state(client, gid)["clues_found"]
    assert found[:3] == ["body_1", "body_2", "body_3"]
