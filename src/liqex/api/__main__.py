"""``uv run python -m liqex.api [--host 127.0.0.1] [--port 8000]``."""

from __future__ import annotations

import argparse

import uvicorn

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Liquidation Explainer API + web UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if args.host not in LOCAL_HOSTS:
        print(
            "WARNING: no authentication. Anyone who can reach this port can spend your RPC quota."
        )
    uvicorn.run("liqex.api.main:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
