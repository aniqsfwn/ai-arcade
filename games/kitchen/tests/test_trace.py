"""The trace command (scripts/trace.py): one round, in time order, from the store, without a prompt or the player's own
wording."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from tests.conftest import FIVE

# loaded by its path: the script's name is also that of a module in Python's own library
_spec = importlib.util.spec_from_file_location("kitchen_trace", Path(__file__).resolve().parents[1] / "scripts" /
                                               "trace.py")
round_trace = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(round_trace)


def test_the_trace_shows_every_stage_call_check_redo_and_the_decision(make_kitchen):
    kitchen = make_kitchen({"critic": [5, 8]})
    secret_entry = "grandmas zebra surprise"
    view = kitchen.play([*FIVE, secret_entry])
    lines = round_trace.trace(Path(kitchen.settings.kitchen_data_dir) / "kitchen.db", view["id"])
    text = "\n".join(lines)
    assert lines[0] == f"round {view['id']}"
    stages = [line.split()[-1] for line in lines if " stage " in line]
    assert stages.index("inspecting_pantry") < stages.index("creating_recipe") < stages.index("judging")
    calls = [line for line in lines if "  call  " in line]
    assert len(calls) == len(kitchen.calls(view["id"])) == 1 + 2 * 3          # inspection + two tries of three agents
    assert all("tokens" in line and "$" in line and " s, " in line for line in calls)
    assert sum(" dish check " in line for line in lines) == 2
    assert "redo        after try 1: reason score, 1 left" in text
    assert "verdict     try 2: 8 out of 10" in text
    assert lines[-2].startswith("decision    served; tries 2, redos 1, final score 8")
    # never the player's own wording, never a prompt
    assert "zebra" not in text.lower() and "DATA (JSON" not in text
