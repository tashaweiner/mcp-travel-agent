# Skynet Two: Travel Agent with MCP

A minimal **MCP server** (flight tools over HTTP) and a **client** that uses either **AWS Bedrock** or **Ollama** as the LLM to drive a travel agent that calls those tools.

## Architecture

- **MCP server**: FastMCP HTTP server exposing `search_flights`, `get_flight_details`, and `get_current_date`. Uses Amadeus API and in-memory session cache.
- **Client**: LangGraph ReAct agent that discovers tools from the MCP server and uses Bedrock or Ollama for the LLM. One CLI entry point.

## 1. Run the MCP server

Install dependencies and set Amadeus env vars:

```bash
pip install -r requirements.txt
export AMADEUS_CLIENT_ID=your_id
export AMADEUS_CLIENT_SECRET=your_secret
```

Optional: `MCP_SERVER_HOST` (default `0.0.0.0`), `MCP_SERVER_PORT` (default `8000`). If port 8000 is already in use, set `MCP_SERVER_PORT=8001` and use `MCP_SERVER_URL=http://localhost:8001` when running the client.

Start the server:

```bash
python -m mcp_server.main
```

**After changing server code**, restart this process (Ctrl+C then run again) so the client and `verify_mcp.py` use the new behavior.

Endpoints: `/health` (liveness), `/ready` (Amadeus configured). Tools are available at `/mcp`.

## 2. Run the client

In another terminal, set the MCP URL and LLM provider:

```bash
export MCP_SERVER_URL=http://localhost:8000
export LLM_PROVIDER=bedrock   # or ollama
```

For **Ollama**:

- Run Ollama locally and pull a model, e.g. `ollama pull llama3.2`
- Optional: `OLLAMA_BASE_URL` (default `http://localhost:11434`), `OLLAMA_MODEL` (default `llama3.2`)

For **Bedrock** (default):

- Configure AWS (e.g. `aws sso login --profile dev`)
- Set `AWS_REGION`, `AWS_PROFILE`, and optionally `BEDROCK_MODEL_ID`

Then run the CLI:

```bash
python main.py
```

The client will check that the MCP server is reachable and that the chosen LLM provider is valid, then start an interactive loop. Use the same session for multi-turn conversation so “get details for flight 2” works after a search.

## Environment variables (summary)

| Variable | Used by | Description |
|----------|---------|-------------|
| `MCP_SERVER_HOST` | Server | Bind host (default `0.0.0.0`) |
| `MCP_SERVER_PORT` | Server | Bind port (default `8000`) |
| `AMADEUS_CLIENT_ID` | Server | Amadeus API client ID |
| `AMADEUS_CLIENT_SECRET` | Server | Amadeus API client secret |
| `MCP_SERVER_URL` | Client | MCP server URL (e.g. `http://localhost:8000`) |
| `LLM_PROVIDER` | Client | `ollama` or `bedrock` |
| `OLLAMA_BASE_URL` | Client | Ollama API URL (default `http://localhost:11434`) |
| `OLLAMA_MODEL` | Client | Ollama model name (default `llama3.2`) |
| `AWS_REGION` | Client | AWS region for Bedrock |
| `AWS_PROFILE` | Client | AWS profile (optional) |
| `BEDROCK_MODEL_ID` | Client | Bedrock model ID (optional) |

Copy `.env.example` to `.env` and fill in values as needed.

## Verification (debugging)

With the MCP server running in one terminal, in another (with the same venv):

```bash
python scripts/verify_mcp.py
```

This checks `/health`, lists tools, calls `get_current_date`, and calls `search_flights(MIA, JFK, 2026-03-15)`. If any step fails, fix the server or env before running the full client.

**Client → server flow:**

1. **Client** (`main.py`) builds a ReAct agent with tools from the MCP server (`get_tools_from_mcp_server(force_refresh=True)`).
2. **Tool schemas** are lenient: `search_flights` accepts `origin`/`destination`/`date` or aliases `from`/`to`/`departure_date`; all optional so validation doesn’t block. Missing required params are caught in the wrapper and return a clear “Missing: …” message.
3. **MCP client** (`mcp_client.call_tool`) injects `session_id` (per thread), maps aliases to `origin`/`destination`/`date`, normalizes dates (e.g. “feb 25” → YYYY-MM-DD) and airport codes (e.g. “miami” → MIA), then sends `tools/call` to the server.
4. **Server** (`mcp_server/main.py`) receives `origin`, `destination`, `date`, `adults`, `session_id`, calls Amadeus, caches results by session, and returns formatted flight list or an error string.

If the agent says “the tool isn’t accepting parameters”, run `verify_mcp.py` to confirm the server and tools work. Then restart the client and try again; the agent should either get results or a clear “Missing: …” message to retry with.
