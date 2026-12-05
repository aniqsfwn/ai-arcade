"""Keep CrewAI from storing or sending anything outside this service.

- Telemetry and tracing are switched off before CrewAI is imported (the brief allows the cloud only for model calls).
- CrewAI saves every crew's latest task prompts and outputs in a SQLite file under the user's app-data folder
  (`%LOCALAPPDATA%\\CrewAI\\<project>\\latest_kickoff_task_outputs.db`), outside the repository and outside account
  deletion. Fridge Wars never replays tasks, so that store is replaced with one that keeps nothing.
"""

from __future__ import annotations

import os

for _name, _value in (("CREWAI_DISABLE_TELEMETRY", "true"), ("OTEL_SDK_DISABLED", "true"),
                      ("CREWAI_TRACING_ENABLED", "false"), ("CREWAI_DISABLE_TRACKING", "true")):
    os.environ.setdefault(_name, _value)

from crewai.utilities import task_output_storage_handler as _handler  # noqa: E402


class _NoTaskOutputStorage:
    """Accepts CrewAI's calls and keeps nothing."""

    def add(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        return None

    def update(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        return None

    def load(self) -> list:
        return []

    def delete_all(self) -> None:
        return None


_handler.KickoffTaskOutputsSQLiteStorage = _NoTaskOutputStorage  # type: ignore[assignment,misc]
