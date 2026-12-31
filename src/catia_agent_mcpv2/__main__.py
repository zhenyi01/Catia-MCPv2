"""Command-line entrypoint for stdio and local Streamable HTTP."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from catia_agent_mcpv2.config import load_settings
from catia_agent_mcpv2.server import create_server


def main() -> None:
    parser = argparse.ArgumentParser(description="CATIA Unified MCP v2")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    args = parser.parse_args()
    settings = load_settings(args.config)
    logging.basicConfig(
        filename=settings.log_path,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    server, service = create_server(settings)
    try:
        if args.transport == "streamable-http":
            if not settings.http_enabled:
                raise SystemExit("Streamable HTTP is disabled in configuration")
            if settings.http_host != "127.0.0.1":
                raise SystemExit("Streamable HTTP must bind to 127.0.0.1")
            server.run(
                "streamable-http",
                host=settings.http_host,
                port=settings.http_port,
                streamable_http_path=settings.http_path,
            )
        else:
            server.run("stdio")
    finally:
        service.close()


if __name__ == "__main__":
    main()
