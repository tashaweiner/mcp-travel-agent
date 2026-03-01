"""Entry point: Travel Agent CLI using MCP server and Bedrock or Ollama."""

import sys

from src.config import config
from src.travel_agent import (
    create_travel_agent,
    get_agent_response,
    get_mcp_client,
)


def validate_config() -> bool:
    """Validate MCP server and LLM provider. Return True if ok."""
    print("Checking configuration...")
    if not config.validate():
        return False
    print("✓ LLM provider configured")
    try:
        client = get_mcp_client()
        if not client.health_check():
            print("✗ MCP server health check failed (is it running?)")
            print("  Start it in another terminal: python -m mcp_server.main")
            return False
        print("✓ MCP server reachable")
    except Exception as e:
        print(f"✗ Cannot reach MCP server: {e}")
        print("  Start the MCP server first in another terminal:")
        print("    python -m mcp_server.main")
        print("  Then set MCP_SERVER_URL (e.g. http://localhost:8000).")
        return False
    print()
    return True


def main() -> None:
    if not validate_config():
        print("\nFix the issues above and try again.")
        sys.exit(1)
    try:
        agent = create_travel_agent()
    except Exception as e:
        print(f"\nError creating agent: {e}")
        sys.exit(1)

    print("\n" + "=" * 60)
    print("         Travel Agent – Flight search (MCP + " + config.llm_provider + ")")
    print("=" * 60)
    print("\nI can help you find domestic US flights. Type 'quit' or 'exit' to end.")
    print("-" * 60 + "\n")

    session_id = "cli-session"
    while True:
        try:
            user_input = input("You: ").strip()
            if not user_input:
                continue
            if user_input.lower() in ("quit", "exit", "bye", "q"):
                print("\nThank you for using Travel Agent. Safe travels!\n")
                break
            print("\nTravel Agent: ", end="", flush=True)
            response = get_agent_response(agent, user_input, session_id)
            print(response)
            print()
        except KeyboardInterrupt:
            print("\n\nGoodbye!\n")
            break
        except Exception as e:
            print(f"\nAn error occurred: {e}\n")


if __name__ == "__main__":
    main()
