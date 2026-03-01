"""Get current date tool for MCP server."""

from datetime import datetime


def get_current_date() -> str:
    """Return current date in human-readable form and YYYY-MM-DD."""
    today = datetime.now()
    return (
        f"Today is {today.strftime('%A, %B %d, %Y')} "
        f"(formatted as: {today.strftime('%Y-%m-%d')})"
    )
