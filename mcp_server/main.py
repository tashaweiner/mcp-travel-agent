"""
MCP Server for Flight Operations.

Provides flight search tools via the Model Context Protocol (MCP) over HTTP.
Uses FastMCP with streamable-http transport.
"""

import os
import logging
import uuid
from typing import Any, Dict

from dotenv import load_dotenv

# Load .env from repo root when running from project root (e.g. python -m mcp_server.main)
load_dotenv()

from fastmcp import FastMCP
from starlette.responses import JSONResponse

from .tools import get_current_date as get_current_date_tool
from .tools import get_flight_details as get_flight_details_tool
from .tools import search_flights as search_flights_tool

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

mcp = FastMCP("Flight MCP Server")
try:
    from fastmcp.server.middleware.logging import LoggingMiddleware
    mcp.add_middleware(LoggingMiddleware())
except Exception as e:
    logger.debug("Optional LoggingMiddleware not available: %s", e)
session_cache: Dict[str, Any] = {}


def _coerce_int(v: Any) -> int:
    if v is None:
        return 1
    if isinstance(v, int):
        return v
    try:
        return int(v)
    except (TypeError, ValueError):
        return 1


# FastMCP passes the MCP "arguments" dict as keyword args to the handler, not a single "params" object.
@mcp.tool()
async def search_flights(
    origin: str = "",
    destination: str = "",
    date: str = "",
    adults: int = 1,
    session_id: str = "",
) -> str:
    """Search for flights between two airports on a specific date. Caches results by session."""
    # Accept aliases: from->origin, to->destination, departure_date->date (client may send those)
    origin = (origin or "").strip()
    destination = (destination or "").strip()
    date_val = (date or "").strip()
    adults = _coerce_int(adults)
    if not session_id:
        session_id = f"server-{uuid.uuid4().hex[:8]}"
    if not origin or not destination or not date_val:
        missing = [n for n, v in [("origin", origin), ("destination", destination), ("date", date_val)] if not v]
        msg = f"search_flights needs origin, destination, and date. Missing: {', '.join(missing)}."
        logger.warning("search_flights rejected: %s", msg)
        return msg
    logger.info(
        "search_flights(origin=%s, destination=%s, date=%s, adults=%s, session_id=%s)",
        origin, destination, date_val, adults, session_id[:16] + "..." if len(session_id) > 16 else session_id,
    )
    out = search_flights_tool(
        origin=origin,
        destination=destination,
        date=date_val,
        adults=adults,
        session_id=session_id,
        session_cache=session_cache,
    )
    logger.info("search_flights result: %s", (out[:200] + "..." if len(out) > 200 else out))
    return out


@mcp.tool()
async def get_flight_details(
    flight_number: str = "1",
    session_id: str = "",
) -> str:
    """Get detailed information about a specific flight from cached search results."""
    if not session_id:
        session_id = f"server-{uuid.uuid4().hex[:8]}"
    logger.info("get_flight_details(flight_number=%s, session_id=%s)", flight_number, session_id[:16] + "..." if len(session_id) > 16 else session_id)
    out = get_flight_details_tool(
        flight_number=(flight_number or "1").strip(),
        session_id=session_id,
        session_cache=session_cache,
    )
    logger.info("get_flight_details result: %s", (out[:150] + "..." if len(out) > 150 else out))
    return out


@mcp.tool()
async def get_current_date(session_id: str = "") -> str:
    """Get the current date for reference when booking flights."""
    # session_id is sent by client but not used for this tool
    out = get_current_date_tool()
    logger.info("get_current_date -> %s", out[:60])
    return out


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Any) -> JSONResponse:
    """Liveness probe: always 200 OK."""
    return JSONResponse({"status": "healthy"})


@mcp.custom_route("/ready", methods=["GET"])
async def readiness_check(request: Any) -> JSONResponse:
    """Readiness: 200 if Amadeus configured, 503 otherwise."""
    client_id = os.getenv("AMADEUS_CLIENT_ID")
    client_secret = os.getenv("AMADEUS_CLIENT_SECRET")
    if client_id and client_secret:
        return JSONResponse({"status": "ready", "amadeus_configured": True})
    logger.warning("Amadeus credentials not configured")
    return JSONResponse(
        {
            "status": "not_ready",
            "amadeus_configured": False,
            "message": "AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET must be set",
        },
        status_code=503,
    )


def main() -> None:
    """Run the MCP server."""
    host = os.getenv("MCP_SERVER_HOST", "0.0.0.0")
    port = int(os.getenv("MCP_SERVER_PORT", "8000"))
    logger.info("Starting Flight MCP Server on %s:%s", host, port)
    logger.info("Tools: search_flights, get_flight_details, get_current_date")
    logger.info("Endpoints: /health, /ready")
    mcp.run(transport="streamable-http", host=host, port=port, stateless_http=True)


if __name__ == "__main__":
    main()
