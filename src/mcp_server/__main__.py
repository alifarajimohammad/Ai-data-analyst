"""Run the telecom MCP server: ``python -m src.mcp_server [--http PORT]``."""

from __future__ import annotations

import argparse

from src.mcp_server.server import server


def main() -> None:
    parser = argparse.ArgumentParser(description="Telecom KPI MCP server")
    parser.add_argument("--http", type=int, metavar="PORT", help="serve streamable HTTP on 127.0.0.1:PORT")
    args = parser.parse_args()
    if args.http:
        server.run(transport="streamable-http", host="127.0.0.1", port=args.http)
    else:
        server.run()


if __name__ == "__main__":
    main()
