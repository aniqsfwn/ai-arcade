"""Start the Fridge Wars service: `python -m app` from games/kitchen."""

from __future__ import annotations

import sys

# CrewAI can print non-ASCII characters; a Windows console defaults to a code page that cannot show them.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

import uvicorn  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402


def main() -> None:
    settings = get_settings()
    uvicorn.run(create_app(settings), host=settings.kitchen_host, port=settings.kitchen_port, proxy_headers=False,
                server_header=False, date_header=False, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
