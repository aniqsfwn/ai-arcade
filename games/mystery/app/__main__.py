"""Start the Midnight Mansion service: `python -m app` from games/mystery."""

from __future__ import annotations

import uvicorn

from app.config import get_settings
from app.main import create_app


def main() -> None:
    settings = get_settings()
    uvicorn.run(create_app(settings), host=settings.mystery_host, port=settings.mystery_port, proxy_headers=False,
                server_header=False, date_header=False, access_log=False, log_level="warning")


if __name__ == "__main__":
    main()
