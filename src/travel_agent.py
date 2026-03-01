"""
Travel agent: LLM (Bedrock or Ollama) + tools from MCP server.

Dynamically builds LangChain tools from MCP server and runs a LangGraph ReAct agent.
Session/thread_id is passed through so get_flight_details can use cached search results.
"""

import contextvars
import logging
from typing import Any, Callable, Dict, List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field, create_model, field_validator

from .config import config
from .mcp_client import MCPClient
from .prompts import SYSTEM_PROMPT

logger = logging.getLogger(__name__)

_mcp_client: Optional[MCPClient] = None
thread_id_context: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "thread_id", default=None
)


def get_mcp_client() -> MCPClient:
    global _mcp_client
    if _mcp_client is None:
        _mcp_client = MCPClient(server_url=config.mcp_server_url)
        logger.info("Initialized MCP client for %s", config.mcp_server_url)
    return _mcp_client


def set_thread_id(thread_id: Optional[str]) -> None:
    thread_id_context.set(thread_id)


def get_thread_id() -> Optional[str]:
    return thread_id_context.get()


# All optional so validation never blocks; we check and prompt in the wrapper if missing.
class SearchFlightsInput(BaseModel):
    """Input for search_flights. Use origin/destination/date or from/to/departure_date."""
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    origin: str = Field(
        default="",
        description="Origin airport: 3-letter IATA e.g. JFK, MIA.",
        alias="from",
    )
    destination: str = Field(
        default="",
        description="Destination airport: 3-letter IATA e.g. MIA, JFK.",
        alias="to",
    )
    date: str = Field(
        default="",
        description="Departure date: YYYY-MM-DD or natural e.g. feb 25.",
        alias="departure_date",
    )
    adults: Optional[int] = Field(default=1, description="Number of adult passengers")

    @field_validator("adults", mode="before")
    @classmethod
    def coerce_adults(cls, v: Any) -> int:
        if v is None:
            return 1
        if isinstance(v, int):
            return v
        try:
            return int(v)
        except (TypeError, ValueError):
            return 1

    @field_validator("origin", "destination", "date", mode="before")
    @classmethod
    def coerce_str(cls, v: Any) -> str:
        if v is None:
            return ""
        return str(v).strip()


class GetFlightDetailsInput(BaseModel):
    """Input for get_flight_details. flight_number can be 1 or '1'."""
    flight_number: str = Field(description="Flight index from search results (1, 2, 3...)")

    @field_validator("flight_number", mode="before")
    @classmethod
    def coerce_flight_number(cls, v: Any) -> str:
        if v is None:
            return "1"
        return str(v).strip()


def _needs_session_id(mcp_tool: Dict[str, Any]) -> bool:
    schema = mcp_tool.get("inputSchema", {})
    props = schema.get("properties", {})
    return "session_id" in props or "session_id" in schema.get("required", [])


def _convert_mcp_schema_to_pydantic(mcp_tool: Dict[str, Any]) -> type[BaseModel]:
    schema = mcp_tool.get("inputSchema", {})
    properties = schema.get("properties", {})
    required = schema.get("required", [])
    field_definitions = {}
    for prop_name, prop_schema in properties.items():
        if prop_name == "session_id":
            continue
        prop_type = prop_schema.get("type", "string")
        description = prop_schema.get("description", "")
        default = prop_schema.get("default")
        is_required = prop_name in required
        if prop_type == "string":
            py_type = str
        elif prop_type == "integer":
            py_type = int
        elif prop_type == "number":
            py_type = float
        elif prop_type == "boolean":
            py_type = bool
        else:
            py_type = str
        if default is not None:
            field_definitions[prop_name] = (py_type, Field(default=default, description=description))
        elif is_required:
            field_definitions[prop_name] = (py_type, Field(..., description=description))
        else:
            field_definitions[prop_name] = (Optional[py_type], Field(default=None, description=description))
    name = mcp_tool["name"].replace("-", "_") + "_Input"
    if not field_definitions:
        return create_model(name)
    return create_model(name, **field_definitions)


def _create_tool_wrapper(mcp_tool: Dict[str, Any]) -> Callable[..., str]:
    tool_name = mcp_tool["name"]
    needs_session = _needs_session_id(mcp_tool)
    schema = mcp_tool.get("inputSchema", {})
    properties = schema.get("properties", {})
    has_params = any(k != "session_id" for k in properties)

    if has_params:
        def wrapper(**kwargs: Any) -> str:
            try:
                if tool_name == "search_flights":
                    origin = (kwargs.get("origin") or kwargs.get("from") or "").strip()
                    destination = (kwargs.get("destination") or kwargs.get("to") or "").strip()
                    date_val = (kwargs.get("date") or kwargs.get("departure_date") or "").strip()
                    if not origin or not destination or not date_val:
                        missing = [x for x, v in [("origin", origin), ("destination", destination), ("date", date_val)] if not v]
                        return f"search_flights needs origin, destination, and date. Missing: {', '.join(missing)}. Use 3-letter IATA codes (e.g. MIA, JFK) and YYYY-MM-DD or a date like 'feb 25'."
                client = get_mcp_client()
                tid = get_thread_id() if needs_session else None
                return client.call_tool(tool_name, kwargs, thread_id=tid)
            except Exception as e:
                logger.exception("MCP tool %s failed", tool_name)
                return f"Error calling {tool_name}: {e}"
    else:
        def wrapper() -> str:
            try:
                client = get_mcp_client()
                tid = get_thread_id() if needs_session else None
                return client.call_tool(tool_name, {}, thread_id=tid)
            except Exception as e:
                logger.exception("MCP tool %s failed", tool_name)
                return f"Error calling {tool_name}: {e}"

    wrapper.__name__ = tool_name
    wrapper.__doc__ = mcp_tool.get("description", f"MCP tool: {tool_name}")
    return wrapper


def create_langchain_tool_from_mcp(mcp_tool: Dict[str, Any]) -> StructuredTool:
    name = mcp_tool["name"]
    description = mcp_tool.get("description", f"MCP tool: {name}")
    # Use lenient schemas so LLM args (adults="1", flight_number=1, etc.) validate
    if name == "search_flights":
        input_model = SearchFlightsInput
    elif name == "get_flight_details":
        input_model = GetFlightDetailsInput
    else:
        input_model = _convert_mcp_schema_to_pydantic(mcp_tool)
    func = _create_tool_wrapper(mcp_tool)
    return StructuredTool.from_function(
        func=func,
        name=name,
        description=description,
        args_schema=input_model,
    )


def get_tools_from_mcp_server(force_refresh: bool = False) -> List[StructuredTool]:
    cache_attr = "_cached_tools"
    if not getattr(get_tools_from_mcp_server, cache_attr, None) or force_refresh:
        client = get_mcp_client()
        try:
            mcp_tools = client.list_tools()
            logger.info("Discovered %s tools from MCP server", len(mcp_tools))
            tools = []
            for t in mcp_tools:
                try:
                    tools.append(create_langchain_tool_from_mcp(t))
                except Exception as e:
                    logger.error("Failed to create tool for %s: %s", t.get("name"), e)
            setattr(get_tools_from_mcp_server, cache_attr, tools)
        except Exception as e:
            logger.error("Failed to fetch tools from MCP: %s", e, exc_info=True)
            setattr(get_tools_from_mcp_server, cache_attr, [])
    return getattr(get_tools_from_mcp_server, cache_attr)


def create_llm():  # noqa: ANN201
    """Create LLM from config: ChatBedrock or ChatOllama."""
    if config.llm_provider == "bedrock":
        from langchain_aws import ChatBedrock
        session = __import__("boto3").Session(
            profile_name=config.aws_profile if config.aws_profile else None,
            region_name=config.aws_region,
        )
        client = session.client("bedrock-runtime")
        return ChatBedrock(
            client=client,
            model_id=config.bedrock_model_id,
            model_kwargs={"temperature": 0.7, "max_tokens": 1024},
        )
    from langchain_ollama import ChatOllama
    return ChatOllama(
        base_url=config.ollama_base_url,
        model=config.ollama_model,
        temperature=0.7,
        num_predict=1024,
    )


def create_travel_agent():  # noqa: ANN201
    """Create LangGraph ReAct agent with LLM and MCP tools."""
    from langgraph.checkpoint.memory import MemorySaver
    from langgraph.prebuilt import create_react_agent

    llm = create_llm()
    # Force refresh so we always use lenient schemas (SearchFlightsInput, etc.)
    tools = get_tools_from_mcp_server(force_refresh=True)
    if not tools:
        raise RuntimeError("No tools from MCP server. Is the server running and MCP_SERVER_URL set?")
    memory = MemorySaver()
    agent = create_react_agent(
        model=llm,
        tools=tools,
        prompt=SYSTEM_PROMPT,
        checkpointer=memory,
    )
    return agent


def get_agent_response(agent: Any, user_input: str, session_id: str = "default") -> str:
    """Invoke agent with user message; use session_id as thread_id and for MCP session."""
    from langchain_core.messages import HumanMessage, AIMessage

    set_thread_id(session_id)
    cfg = {"configurable": {"thread_id": session_id}}
    response = agent.invoke(
        {"messages": [HumanMessage(content=user_input)]},
        config=cfg,
    )
    messages = response.get("messages", [])
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            return msg.content or ""
    return "I couldn't generate a response. Please try again."
