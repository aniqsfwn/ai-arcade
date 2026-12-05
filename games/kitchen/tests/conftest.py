"""Shared fixtures. Every test uses the practice model: no API key, no network, no cost."""

from __future__ import annotations

import os
import sys
import time

for _name, _value in (("CREWAI_DISABLE_TELEMETRY", "true"), ("OTEL_SDK_DISABLED", "true"),
                      ("CREWAI_TRACING_ENABLED", "false"), ("CREWAI_DISABLE_TRACKING", "true")):
    os.environ.setdefault(_name, _value)
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import Settings  # noqa: E402
from app.llm import PracticeLLM  # noqa: E402
from app.main import create_app  # noqa: E402

SECRET = "test-internal-secret-0123456789-abcdefghijkl"
PLAYER = "AA-PLAYER01"
OTHER = "AA-PLAYER02"


class Gateway:
    """Stands in for the gateway's internal routes and records what the service sent."""

    def __init__(self) -> None:
        self.results: list[dict] = []
        self.usage: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        import json

        assert request.headers.get("x-internal-secret") == SECRET
        body = json.loads(request.content)
        if request.url.path == "/internal/results":
            self.results.append(body)
        elif request.url.path == "/internal/usage":
            self.usage.append(body)
        return httpx.Response(200, json={"ok": True})


class Kitchen:
    """A running service plus handles on the practice models it created."""

    def __init__(self, tmp_path, script: dict | None = None, **settings) -> None:
        self.models: list[PracticeLLM] = []
        self.gateway = Gateway()

        def factory(recorder):  # noqa: ANN001, ANN202
            model = PracticeLLM(model="fake", recorder=recorder, script=dict(script or {}))
            self.models.append(model)
            return model

        values = {"internal_secret": SECRET, "llm_provider": "fake", "kitchen_data_dir": str(tmp_path),
                  "gateway_internal_url": "http://gateway.test", "log_level": "WARNING", "log_dir": "",
                  "kitchen_job_timeout_s": 60.0}
        values.update(settings)
        self.settings = Settings(**values)
        self.app = create_app(self.settings, llm_factory=factory,
                              gateway_transport=httpx.MockTransport(self.gateway.handler))
        self.client = TestClient(self.app)

    def __enter__(self) -> Kitchen:
        self.client.__enter__()
        return self

    def __exit__(self, *exc) -> None:  # noqa: ANN002
        self.client.__exit__(*exc)

    def headers(self, player: str = PLAYER) -> dict:
        return {"X-Internal-Secret": SECRET, "X-Player-Id": player, "X-Request-Id": "req_test12345678"}

    def new_round(self, player: str = PLAYER) -> dict:
        reply = self.client.post("/games", headers=self.headers(player))
        assert reply.status_code in (200, 201), reply.text
        return reply.json()

    def cook(self, round_id: str, ingredients: list, allergies: list | None = None, player: str = PLAYER):
        return self.client.post(f"/games/{round_id}/cook", headers=self.headers(player),
                                json={"ingredients": ingredients, "allergies": allergies or []})

    def view(self, round_id: str, player: str = PLAYER) -> dict:
        reply = self.client.get(f"/games/{round_id}", headers=self.headers(player))
        assert reply.status_code == 200, reply.text
        return reply.json()

    def wait(self, round_id: str, timeout: float = 60.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            view = self.view(round_id)
            if view["status"] in ("served", "refused", "failed"):
                return view
            time.sleep(0.05)
        raise AssertionError(f"round {round_id} did not finish: {view['status']} / {view['stage']}")

    def play(self, ingredients: list, allergies: list | None = None, player: str = PLAYER) -> dict:
        round_id = self.new_round(player)["id"]
        reply = self.cook(round_id, ingredients, allergies, player)
        assert reply.status_code == 202, reply.text
        return self.wait(round_id)

    def prompts(self, step: str) -> list[str]:
        """One string per call of the given agent step (all its messages joined), across this service's models."""
        return ["\n".join(m["content"] for m in p["messages"]) for model in self.models for p in model.prompts
                if p["step"] == step]

    def calls(self, round_id: str) -> list[dict]:
        return self.app.state.store.calls(round_id)


FIVE = ["tomatoes", "onion", "garlic", "spaghetti", "cheddar cheese"]


@pytest.fixture
def kitchen(tmp_path):
    with Kitchen(tmp_path) as service:
        yield service


@pytest.fixture
def make_kitchen(tmp_path):
    made: list[Kitchen] = []

    def make(script: dict | None = None, **settings) -> Kitchen:
        service = Kitchen(tmp_path / f"k{len(made)}", script, **settings).__enter__()
        made.append(service)
        return service

    yield make
    for service in made:
        service.__exit__(None, None, None)
