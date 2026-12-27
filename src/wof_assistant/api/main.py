"""CLI entrypoint to launch the Wings of Fire FastAPI server locally.

Usage:
    python -m wof_assistant.api.main
    # Interactive Swagger docs: http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

import uvicorn


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="wof-api",
        description="Run the Wings of Fire Lore Assistant FastAPI server.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Auto-reload on code edits")
    args = parser.parse_args(argv)

    uvicorn.run(
        "wof_assistant.api.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
