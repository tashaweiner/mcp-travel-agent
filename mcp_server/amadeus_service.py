"""Amadeus API client for the MCP server (standalone, uses env vars)."""

import os
from datetime import datetime
from typing import Any, Optional

from amadeus import Client, ResponseError


class AmadeusService:
    """Service for Amadeus Flight API: search flights, format results, get by index."""

    def __init__(self) -> None:
        client_id = os.getenv("AMADEUS_CLIENT_ID")
        client_secret = os.getenv("AMADEUS_CLIENT_SECRET")
        if not client_id or not client_secret:
            raise ValueError(
                "Amadeus credentials not configured. "
                "Set AMADEUS_CLIENT_ID and AMADEUS_CLIENT_SECRET."
            )
        self.client = Client(client_id=client_id, client_secret=client_secret)

    def search_flights(
        self,
        origin: str,
        destination: str,
        date: str,
        adults: int = 1,
        non_stop: bool = True,
        max_results: int = 10,
    ) -> dict[str, Any]:
        origin = origin.upper().strip()
        destination = destination.upper().strip()
        if len(origin) != 3 or len(destination) != 3:
            return {
                "success": False,
                "error": "Airport codes must be 3-letter IATA codes (e.g., 'JFK', 'LAX')",
                "data": [],
                "count": 0,
            }
        try:
            departure_date = datetime.strptime(date, "%Y-%m-%d")
            if departure_date.date() < datetime.now().date():
                return {
                    "success": False,
                    "error": "Departure date must be in the future",
                    "data": [],
                    "count": 0,
                }
        except ValueError:
            return {
                "success": False,
                "error": "Date must be in YYYY-MM-DD format (e.g., '2026-03-15')",
                "data": [],
                "count": 0,
            }
        try:
            response = self.client.shopping.flight_offers_search.get(
                originLocationCode=origin,
                destinationLocationCode=destination,
                departureDate=date,
                adults=adults,
                nonStop="true" if non_stop else "false",
                max=max_results,
            )
            return {
                "success": True,
                "data": response.data,
                "count": len(response.data),
                "error": None,
            }
        except ResponseError as e:
            error_message = str(e)
            if "INVALID" in error_message.upper():
                error_message = f"Invalid airport code. Check '{origin}' and '{destination}'."
            elif "NO FLIGHT" in error_message.upper():
                error_message = f"No flights found from {origin} to {destination} on {date}."
            return {
                "success": False,
                "error": error_message,
                "data": [],
                "count": 0,
            }
        except Exception as e:
            return {
                "success": False,
                "error": f"An unexpected error occurred: {str(e)}",
                "data": [],
                "count": 0,
            }

    def format_flight_results(self, search_results: dict[str, Any]) -> str:
        if not search_results.get("success"):
            return f"Search failed: {search_results.get('error', 'Unknown error')}"
        flights = search_results.get("data", [])
        if not flights:
            return "No flights found matching your criteria."
        lines = [f"Found {len(flights)} flight(s):\n"]
        for i, flight in enumerate(flights, 1):
            lines.append(self._format_single_flight(i, flight))
        return "\n".join(lines)

    def _format_single_flight(self, index: int, flight: dict) -> str:
        try:
            price = flight.get("price", {})
            total_price = price.get("total", "N/A")
            currency = price.get("currency", "USD")
            itineraries = flight.get("itineraries", [])
            if not itineraries:
                return f"Flight {index}: Unable to parse flight details"
            itinerary = itineraries[0]
            segments = itinerary.get("segments", [])
            if not segments:
                return f"Flight {index}: No segment information available"
            first_segment = segments[0]
            last_segment = segments[-1]
            departure = first_segment.get("departure", {})
            arrival = last_segment.get("arrival", {})
            dep_time = self._format_datetime(departure.get("at", ""))
            arr_time = self._format_datetime(arrival.get("at", ""))
            carrier_code = first_segment.get("carrierCode", "??")
            flight_number = first_segment.get("number", "???")
            duration = self._format_duration(itinerary.get("duration", ""))
            stops_text = "Direct" if len(segments) == 1 else f"{len(segments) - 1} stop(s)"
            return (
                f"\n**Flight {index}:** {carrier_code}{flight_number}\n"
                f"  Route: {departure.get('iataCode', '???')} → {arrival.get('iataCode', '???')}\n"
                f"  Departure: {dep_time}\n"
                f"  Arrival: {arr_time}\n"
                f"  Duration: {duration}\n"
                f"  Type: {stops_text}\n"
                f"  Price: {currency} {total_price}\n"
            )
        except Exception as e:
            return f"Flight {index}: Error formatting - {str(e)}"

    def _format_datetime(self, iso_datetime: str) -> str:
        if not iso_datetime:
            return "N/A"
        try:
            dt = datetime.fromisoformat(iso_datetime.replace("Z", "+00:00"))
            return dt.strftime("%b %d, %Y at %I:%M %p")
        except ValueError:
            return iso_datetime

    def _format_duration(self, iso_duration: str) -> str:
        if not iso_duration:
            return "N/A"
        duration = iso_duration.replace("PT", "")
        hours, minutes = 0, 0
        if "H" in duration:
            parts = duration.split("H")
            hours = int(parts[0])
            duration = parts[1] if len(parts) > 1 else ""
        if "M" in duration:
            minutes = int(duration.replace("M", ""))
        if hours and minutes:
            return f"{hours}h {minutes}m"
        if hours:
            return f"{hours}h"
        if minutes:
            return f"{minutes}m"
        return "N/A"

    def get_flight_by_index(
        self, search_results: dict[str, Any], index: int
    ) -> Optional[dict]:
        if not search_results.get("success"):
            return None
        flights = search_results.get("data", [])
        if 1 <= index <= len(flights):
            return flights[index - 1]
        return None


_amadeus_service: Optional[AmadeusService] = None


def get_amadeus_service() -> AmadeusService:
    global _amadeus_service
    if _amadeus_service is None:
        _amadeus_service = AmadeusService()
    return _amadeus_service
