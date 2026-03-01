#!/usr/bin/env python3
"""
Quick verification that the MCP server is up and tools work.
Run with the MCP server already running: python -m mcp_server.main

Usage (from repo root, with venv active):
  python scripts/verify_mcp.py

If you see "validation error" or "Missing required argument", RESTART the MCP server
in the other terminal (Ctrl+C then python -m mcp_server.main) and run this again.
"""
import os
import sys

# Add repo root so we can import src
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import config
from src.mcp_client import MCPClient

# Responses that mean the server is running OLD code (expects single "params" object)
SERVER_NEEDS_RESTART = ("validation error", "missing required argument", "unexpected keyword argument")


def _server_needs_restart(out: str) -> bool:
    lower = (out or "").lower()
    return any(phrase in lower for phrase in SERVER_NEEDS_RESTART)


def main() -> None:
    url = config.mcp_server_url
    print(f"MCP server URL: {url}")
    print("(If tools fail with validation errors, restart the server: python -m mcp_server.main)\n")
    print("Checking /health...", end=" ")
    client = MCPClient(server_url=url)
    if not client.health_check():
        print("FAILED")
        print("  Start the server: python -m mcp_server.main")
        sys.exit(1)
    print("OK")

    print("Listing tools...", end=" ")
    tools = client.list_tools()
    if not tools:
        print("FAILED (no tools)")
        sys.exit(1)
    names = [t.get("name") for t in tools]
    print(f"OK ({', '.join(names)})")

    print("Calling get_current_date...", end=" ")
    try:
        out = client.call_tool("get_current_date", {})
        if _server_needs_restart(out):
            print("FAILED")
            print(f"  -> {out[:300]}...")
            print("\n*** Server is running old code. Restart it: Ctrl+C then python -m mcp_server.main ***")
            sys.exit(1)
        print("OK")
        print(f"  -> {out[:80]}...")
    except Exception as e:
        print(f"FAILED: {e}")
        sys.exit(1)

    print("Calling search_flights(origin=MIA, destination=JFK, date=...)...", end=" ")
    try:
        out = client.call_tool(
            "search_flights",
            {"origin": "MIA", "destination": "JFK", "date": "2026-03-15", "adults": 1},
        )
        if _server_needs_restart(out):
            print("FAILED")
            print(f"  -> {out[:300]}...")
            print("\n*** Server is running old code. Restart it: Ctrl+C then python -m mcp_server.main ***")
            sys.exit(1)
        print("OK")
        print(f"  -> {out[:200]}..." if len(out) > 200 else f"  -> {out}")
    except Exception as e:
        print(f"FAILED: {e}")
        sys.exit(1)

    print("\nMCP verification passed.")
    client.close()


if __name__ == "__main__":
    main()
