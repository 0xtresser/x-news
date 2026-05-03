"""Start the X-News web server with scheduler.

Usage:
    .venv/bin/python run_web.py              # Default: port 8000
    .venv/bin/python run_web.py --port 3001  # Custom port
    .venv/bin/python run_web.py --no-scheduler  # API only, no auto-scanning
"""

from __future__ import annotations

import argparse
import os

import uvicorn


def main() -> None:
    parser = argparse.ArgumentParser(description="X-News Web Server")
    parser.add_argument(
        "--port", type=int, default=None, help="Port (default: from .env or 8000)"
    )
    parser.add_argument("--host", default="0.0.0.0", help="Host (default: 0.0.0.0)")
    parser.add_argument(
        "--no-scheduler", action="store_true", help="Disable auto-scanning"
    )
    parser.add_argument(
        "--reload", action="store_true", help="Auto-reload on code changes (dev)"
    )
    args = parser.parse_args()

    if args.no_scheduler:
        os.environ["ENABLE_SCHEDULER"] = "false"

    # Import settings after env override
    from src.config import settings

    port = args.port or settings.web_port

    uvicorn.run(
        "src.api.app:app",
        host=args.host,
        port=port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
