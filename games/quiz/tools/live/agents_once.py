"""One real call each to the question writer, the fact checker and the host (counted in var/quiz/real-calls.jsonl):
does each reply parse into its schema, does Python accept the question, and do the host's lines come back. Prints the
public question and the outcomes, never the key letter, the explanation or any .env value.

    .venv\Scripts\python tools\live\agents_once.py        (from games/quiz)
"""

import asyncio
import json
import os
import sys
from pathlib import Path

os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.agents import checker, host, question_writer  # noqa: E402
from app.agents.models import live_model  # noqa: E402
from app.config import get_settings  # noqa: E402


async def main() -> None:
    settings = get_settings()
    out: dict = {}
    writer = question_writer.make_writer_agent(live_model(settings, "writer"))
    try:
        written = await question_writer.write(writer, "live-check-0001", 1, 5, [], "Space")
    except ValueError as error:
        print(json.dumps({"writer": f"not usable: {error}"}))
        return
    out["writer"] = {"parsed": True, "question": written.public.model_dump(mode="json")}
    verdict = await checker.check(checker.make_checker_agent(live_model(settings, "checker")), written.public)
    out["checker"] = {"parsed": True, "verdict": verdict.verdict, "confidence": verdict.confidence,
                      "accepted_by_python": checker.accepts(verdict, written.letter)}
    try:
        lines = await host.opening(host.make_host_agent(live_model(settings, "host")), written.public, 1, 5)
        out["host"] = {"parsed": True, **lines.model_dump()}
    except ValueError as error:
        out["host"] = {"parsed": False, "error": str(error)}
    print(json.dumps(out, indent=1))


asyncio.run(main())
