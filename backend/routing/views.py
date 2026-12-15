from datetime import datetime, timezone

from rest_framework.decorators import api_view
from rest_framework.response import Response

from .services import geocode, plan_trip


@api_view(["GET"])
def health(request):
    return Response({"status": "ok"})


@api_view(["GET"])
def geocode_view(request):
    q = request.query_params.get("q", "").strip()
    if not q:
        return Response({"error": "q is required"}, status=400)
    try:
        result = geocode(q)
    except Exception as exc:
        return Response({"error": f"Geocoding failed: {exc}"}, status=502)
    if not result:
        return Response({"error": f"No match for '{q}'"}, status=404)
    return Response(result)


@api_view(["POST"])
def routes_view(request):
    data = request.data
    origin = str(data.get("origin", "")).strip()
    destination = str(data.get("destination", "")).strip()
    if not origin or not destination:
        return Response({"error": "origin and destination are required"}, status=400)
    try:
        load_lb = float(data.get("load_lb", 0))
        spacing = float(data.get("spacing_miles", 25))
    except (TypeError, ValueError):
        return Response({"error": "load_lb and spacing_miles must be numbers"}, status=400)
    if spacing not in (10, 25, 50):
        return Response({"error": "spacing_miles must be 10, 25 or 50"}, status=400)
    if load_lb < 0:
        return Response({"error": "load_lb must be >= 0"}, status=400)
    raw_departure = data.get("departure")
    try:
        departure = (datetime.fromisoformat(str(raw_departure).replace("Z", "+00:00"))
                     if raw_departure else datetime.now(timezone.utc))
    except ValueError:
        return Response({"error": "departure must be ISO 8601"}, status=400)
    if departure.tzinfo is None:
        departure = departure.replace(tzinfo=timezone.utc)
    try:
        return Response(plan_trip(origin, destination, departure, load_lb, spacing))
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)
    except Exception as exc:
        return Response({"error": f"Routing/weather service failed: {exc}"}, status=502)
