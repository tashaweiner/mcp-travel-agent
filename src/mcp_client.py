"""Simple MCP HTTP client: list_tools, call_tool, health_check. Session ID per thread."""

import json
import logging
import re
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)

MCP_PROTOCOL_VERSION = "2025-06-18"


def _parse_sse_response(raw: str) -> Dict[str, Any]:
    """Parse SSE body (event: message / data: {...}) to a single JSON-RPC response dict."""
    if not raw or not raw.strip():
        raise ValueError("Empty response")
    data_lines: List[str] = []
    for line in raw.splitlines():
        if line.startswith("data:"):
            data_lines.append(line[5:].strip())
    # One or more data lines; join in case JSON was split
    data_block = "\n".join(data_lines)
    if not data_block:
        raise ValueError("No data in SSE response")
    # First complete JSON object (FastMCP often sends one "data: {...}" line)
    try:
        return json.loads(data_block)
    except json.JSONDecodeError:
        pass
    # Try first line only
    if data_lines:
        try:
            return json.loads(data_lines[0])
        except json.JSONDecodeError:
            pass
    raise ValueError(f"Could not parse SSE as JSON: {raw[:300]}")


def _normalize_search_date(date_val: Any) -> str:
    """Convert date to YYYY-MM-DD. Accepts 'feb 20', '2/20', '2026-02-20', etc."""
    if not date_val:
        return ""
    s = str(date_val).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", s):
        return s
    now = datetime.now()
    year = now.year
    formats = [
        "%b %d",        # Feb 20
        "%B %d",        # February 20
        "%m/%d",        # 02/20
        "%m/%d/%Y",     # 02/20/2026
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(s, fmt)
            if dt.year == 1900:
                dt = dt.replace(year=year)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    # Try m/d or m/d/yy with flexible digits
    parts = re.split(r"[/\s-]+", s)
    if len(parts) >= 2 and all(p.isdigit() for p in parts[:2]):
        try:
            m, d = int(parts[0]), int(parts[1])
            y = int(parts[2]) if len(parts) > 2 else year
            if len(parts) > 2 and y < 100:
                y += 2000
            dt = datetime(y, m, d)
            return dt.strftime("%Y-%m-%d")
        except (ValueError, IndexError):
            pass
    return s


# Common city/region -> IATA code so agent can pass "miami" / "nyc"
_ORIGIN_DEST_ALIASES: Dict[str, str] = {
    "miami": "MIA",
    "nyc": "JFK",
    "new york": "JFK",
    "new york city": "JFK",
    "la": "LAX",
    "los angeles": "LAX",
    "sf": "SFO",
    "san francisco": "SFO",
    "chicago": "ORD",
    "boston": "BOS",
    "seattle": "SEA",
    "denver": "DEN",
    "atlanta": "ATL",
    "dallas": "DFW",
    "dc": "DCA",
    "washington": "DCA",
    "las vegas": "LAS",
    "phoenix": "PHX",
    "houston": "IAH",
    "orlando": "MCO",
}


def _normalize_airport_code(code: Any) -> str:
    """Return 3-letter IATA; if input looks like city name, map from _ORIGIN_DEST_ALIASES."""
    if code is None:
        return ""
    s = str(code).strip()
    if len(s) == 3 and s.isalpha():
        return s.upper()
    key = s.lower()
    return _ORIGIN_DEST_ALIASES.get(key, s.upper() if len(s) == 3 else s)


class MCPClient:
    """MCP client: talks to MCP server over HTTP (Streamable HTTP). Requires initialize first."""

    def __init__(self, server_url: str, timeout: float = 30.0) -> None:
        self.server_url = server_url.rstrip("/")
        self.timeout = timeout
        self.mcp_endpoint = f"{self.server_url}/mcp"
        self.session_map: Dict[str, str] = {}
        self._mcp_session_id: Optional[str] = None
        self._initialized: bool = False
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout),
            headers={
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
                "Content-Type": "application/json",
            },
        )

    def _ensure_initialized(self) -> None:
        """Initialize MCP session. FastMCP may return SSE and/or run stateless (no session id)."""
        if self._initialized:
            return
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "skynet-two-client", "version": "1.0.0"},
            },
        }
        headers = {
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
            "Content-Type": "application/json",
        }
        r = self._client.post(self.mcp_endpoint, json=payload, headers=headers)
        r.raise_for_status()
        raw = r.text or r.content.decode("utf-8", errors="replace")
        # Session ID: response headers first, then body (may be SSE)
        for k, v in r.headers.items():
            if k.lower() == "mcp-session-id":
                self._mcp_session_id = v.strip()
                break
        if not self._mcp_session_id and raw:
            try:
                body = _parse_sse_response(raw) if "event:" in raw or "data:" in raw else json.loads(raw)
                self._mcp_session_id = (body.get("result") or {}).get("sessionId")
            except (json.JSONDecodeError, ValueError):
                pass
        # Mark initialized even without session id (FastMCP stateless_http often omits it)
        self._initialized = True
        if self._mcp_session_id:
            notif = {"jsonrpc": "2.0", "method": "notifications/initialized"}
            h2 = {**headers, "Mcp-Session-Id": self._mcp_session_id}
            r2 = self._client.post(self.mcp_endpoint, json=notif, headers=h2)
            r2.raise_for_status()

    def _get_session_id(self, thread_id: Optional[str] = None) -> str:
        if thread_id is None:
            thread_id = "default"
        if thread_id not in self.session_map:
            self.session_map[thread_id] = f"session-{uuid.uuid4().hex[:8]}"
        return self.session_map[thread_id]

    def _request(
        self, method: str, params: Optional[Dict[str, Any]] = None, session_id: Optional[str] = None
    ) -> Dict[str, Any]:
        self._ensure_initialized()
        payload: Dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params:
            payload["params"] = params
        headers = {
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
            "Content-Type": "application/json",
        }
        if self._mcp_session_id:
            headers["Mcp-Session-Id"] = self._mcp_session_id
        r = self._client.post(self.mcp_endpoint, json=payload, headers=headers)
        r.raise_for_status()
        raw = r.text or r.content.decode("utf-8", errors="replace")
        if not raw or not raw.strip():
            raise Exception(
                f"MCP server returned empty body for {method} (status={r.status_code}). "
                "Ensure the MCP server is running (python -m mcp_server.main)."
            )
        try:
            if "event:" in raw or (raw.strip().startswith("data:") or "\ndata:" in raw):
                data = _parse_sse_response(raw)
            else:
                data = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as e:
            raise Exception(
                f"MCP server returned non-JSON for {method}: {raw[:200]}. {e}"
            ) from e
        if "error" in data:
            raise Exception(data["error"].get("message", "Unknown MCP error"))
        return data

    def list_tools(self) -> List[Dict[str, Any]]:
        """List tools from the MCP server."""
        resp = self._request("tools/list")
        result = resp.get("result") or {}
        return result.get("tools", [])

    def call_tool(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        thread_id: Optional[str] = None,
    ) -> str:
        """Call an MCP tool. Injects session_id from thread_id if not in arguments."""
        session_id = self._get_session_id(thread_id)
        args = dict(arguments)
        if "session_id" not in args:
            args["session_id"] = session_id
        # Normalize search_flights args: accept from/to/departure_date, normalize values
        if tool_name == "search_flights":
            # Map aliases to server param names
            if "from" in args and "origin" not in args:
                args["origin"] = args.pop("from", "")
            if "to" in args and "destination" not in args:
                args["destination"] = args.pop("to", "")
            if "departure_date" in args and "date" not in args:
                args["date"] = args.pop("departure_date", "")
            if args.get("date"):
                args["date"] = _normalize_search_date(args["date"])
            if args.get("origin"):
                args["origin"] = _normalize_airport_code(args["origin"])
            if args.get("destination"):
                args["destination"] = _normalize_airport_code(args["destination"])
            if "adults" not in args or args["adults"] is None:
                args["adults"] = 1
            else:
                try:
                    args["adults"] = int(args["adults"])
                except (TypeError, ValueError):
                    args["adults"] = 1
        resp = self._request(
            "tools/call",
            params={"name": tool_name, "arguments": args},
            session_id=session_id,
        )
        result = resp.get("result")
        if result is None:
            return ""
        if isinstance(result, str):
            return result
        content = result.get("content", [])
        if isinstance(content, list):
            texts = [c.get("text", "") for c in content if c.get("type") == "text"]
            return "\n".join(texts) if texts else str(result)
        return str(result)

    def health_check(self) -> bool:
        """Return True if server /health returns 200."""
        try:
            r = self._client.get(f"{self.server_url}/health", timeout=5.0)
            return r.status_code == 200
        except Exception as e:
            logger.warning("Health check failed: %s", e)
            return False

    def close(self) -> None:
        self._client.close()
