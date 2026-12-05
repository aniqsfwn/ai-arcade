"""Start the gateway: `python -m app` from the gateway folder."""

from __future__ import annotations

import uvicorn

from app.config import get_settings
from app.main import create_app


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        create_app(settings),
        host=settings.gateway_host,
        port=settings.gateway_port,
        proxy_headers=False,   # the gateway decides itself which X-Forwarded-For to trust (app.deps.client_ip)
        server_header=False,
        date_header=False,
        access_log=False,      # our own JSON request log replaces it and never logs query strings
        log_level="warning",
    )


if __name__ == "__main__":
    main()
