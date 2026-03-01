"""Search flights tool for MCP server."""

from typing import Any

from ..amadeus_service import get_amadeus_service


def search_flights(
    origin: str,
    destination: str,
    date: str,
    adults: int,
    session_id: str,
    session_cache: dict[str, Any],
) -> str:
    """Search flights and cache results by session_id."""
    try:
        amadeus_service = get_amadeus_service()
        results = amadeus_service.search_flights(
            origin=origin,
            destination=destination,
            date=date,
            adults=adults,
            non_stop=True,
            max_results=10,
        )
        session_cache[session_id] = {
            "session_id": session_id,
            "search_params": {"origin": origin, "destination": destination, "date": date, "adults": adults},
            "search_results": results,
        }
        return amadeus_service.format_flight_results(results)
    except ValueError as e:
        return f"Configuration error: {str(e)}"
    except Exception as e:
        return f"Error searching for flights: {str(e)}"
