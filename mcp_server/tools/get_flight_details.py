"""Get flight details tool for MCP server."""

import re
from typing import TYPE_CHECKING, Any

from ..amadeus_service import get_amadeus_service

if TYPE_CHECKING:
    from ..amadeus_service import AmadeusService


def _format_detailed_flight(
    flight: dict, index: int, amadeus_service: "AmadeusService"
) -> str:
    base_info = amadeus_service._format_single_flight(index, flight)
    details = [base_info]
    itineraries = flight.get("itineraries", [])
    if itineraries:
        itinerary = itineraries[0]
        segments = itinerary.get("segments", [])
        if len(segments) > 1:
            details.append("\n**Flight Segments:**")
            for i, segment in enumerate(segments, 1):
                dep = segment.get("departure", {})
                arr = segment.get("arrival", {})
                carrier = segment.get("carrierCode", "??")
                number = segment.get("number", "???")
                dep_airport = dep.get("iataCode", "???")
                dep_time = amadeus_service._format_datetime(dep.get("at", ""))
                arr_airport = arr.get("iataCode", "???")
                arr_time = amadeus_service._format_datetime(arr.get("at", ""))
                details.append(
                    f"  Segment {i}: {carrier}{number} "
                    f"{dep_airport} ({dep_time}) → {arr_airport} ({arr_time})"
                )
    price = flight.get("price", {})
    if price:
        base_price = price.get("base", "")
        total = price.get("total", "")
        if base_price and total and base_price != total:
            details.append(
                f"\n**Price Breakdown:**\n  Base Fare: USD {base_price}\n  Total (with taxes): USD {total}"
            )
    return "\n".join(details)


def get_flight_details(
    flight_number: str,
    session_id: str,
    session_cache: dict[str, Any],
) -> str:
    """Get detailed info for a flight from cached search (by index 1, 2, 3... or identifier)."""
    try:
        if session_id not in session_cache:
            return f"No search results for session {session_id}. Please run search_flights first."
        cached = session_cache[session_id]
        search_results = cached.get("search_results")
        if not search_results:
            return f"No search results for session {session_id}. Please run search_flights first."
        amadeus_service = get_amadeus_service()
        try:
            flight_index = int(flight_number)
            flight = amadeus_service.get_flight_by_index(search_results, flight_index)
            if flight:
                return _format_detailed_flight(flight, flight_index, amadeus_service)
            return f"Flight {flight_index} not found in search results."
        except ValueError:
            match = re.match(r"(\d+)", flight_number)
            if match:
                flight_index = int(match.group(1))
                flight = amadeus_service.get_flight_by_index(search_results, flight_index)
                if flight:
                    return _format_detailed_flight(flight, flight_index, amadeus_service)
            return f"Could not find flight '{flight_number}'. Use a number from search results (1, 2, 3, ...)."
    except Exception as e:
        return f"Error retrieving flight details: {str(e)}"
