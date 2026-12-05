"""Quiz Showdown's agents for the `adk web` developer page (brief section 3.3), on the practice models: no network,
no cost. One ADK Workflow prepares one round the way the brief draws it: the writer creates the question, its four
options and the key; Python checks it and splits the key off (the key goes no further); the public question then fans
out in parallel to the fact checker, the host and the three contestants (rookie, professor, joker), and a JoinNode
joins their answers. Type a category (for example "Science") to run it.

From games/quiz (the page opens on http://127.0.0.1:8310):
  .venv/Scripts/adk web --host 127.0.0.1 --port 8310 adk_agents
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # games/quiz, for the app package

from google.adk import Event, Workflow  # noqa: E402
from google.adk.workflow import JoinNode  # noqa: E402

from app.agents import checker, contestant, host, question_writer  # noqa: E402
from app.agents.models import practice_models  # noqa: E402
from app.agents.run import parse  # noqa: E402
from app.agents.schemas import WriterOut  # noqa: E402
from app.models import LETTERS  # noqa: E402
from app.writer import shuffle_and_split  # noqa: E402

MODELS = practice_models()
ROUND, ROUNDS = 1, 5


def _text(node_input) -> str:  # noqa: ANN001
    if isinstance(node_input, str):
        return node_input
    parts = getattr(node_input, "parts", None)
    if parts:
        return "".join(p.text or "" for p in parts)
    return json.dumps(node_input) if isinstance(node_input, dict) else str(node_input or "")


def writer_request(node_input) -> Event:  # noqa: ANN001
    """What the player typed becomes the writer's request (a category; the practice writer takes it from its bank)."""
    category = _text(node_input).strip()[:40] or "Science"
    return Event(output=json.dumps({"game": "adk-web-demo-01", "round": ROUND, "rounds": ROUNDS, "category": category,
                                    "difficulty": "easy", "avoid": []}))


def split_off_the_key(node_input) -> Event:  # noqa: ANN001
    """Python, not a model: validate the writer's reply, shuffle the options and keep the key here. Only the public
    question goes on to the panel."""
    out = parse(_text(node_input), WriterOut)
    written = shuffle_and_split(out.category, out.difficulty, out.question, list(out.options), LETTERS.index(out.answer),
                                out.explanation, "adk-web-demo-01", ROUND)
    return Event(output=written.public.model_dump_json())


def host_request(node_input) -> Event:  # noqa: ANN001
    """The host's input: the same public question, with the round it is for."""
    return Event(output=json.dumps({"round": ROUND, "rounds": ROUNDS, "final": False,
                                    "question": json.loads(_text(node_input))}))


def collect(node_input) -> Event:  # noqa: ANN001
    return Event(output=node_input)


writer = question_writer.make_writer_agent(MODELS["writer"])
fact_checker = checker.make_checker_agent(MODELS["checker"])
presenter = host.make_host_agent(MODELS["host"])
panel = [contestant.make_contestant_agent(c, MODELS["contestant"]) for c in ("rookie", "professor", "joker")]
join = JoinNode(name="join")

root_agent = Workflow(name="quiz_panel", edges=[
    ("START", writer_request, writer, split_off_the_key, (fact_checker, host_request, *panel), join, collect),
    (host_request, presenter, join),
])
