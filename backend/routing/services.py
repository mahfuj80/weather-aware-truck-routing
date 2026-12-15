"""External API clients + route/weather orchestration.

APIs (all free, no key required):
- Nominatim (OpenStreetMap) for geocoding.
- OSRM public demo server for driving routes with alternatives.
- Open-Meteo for hourly weather forecasts.

Unit conversions: Open-Meteo precipitation is mm/hr -> inch/hr ( /25.4 ),
snowfall is cm/hr -> inch/hr ( /2.54 ), wind requested directly in mph.
Note: Open-Meteo "precipitation" includes rain + showers + snow water
equivalent; we treat it as the rain-rate proxy and use the separate
snowfall field for the snow rule. This is documented in the README.
"""
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import requests

from .risk import classify, recommend, LEVELS

UA = {"User-Agent": "spotter-weather-routing-assessment/1.0 (Mahfujur Rahman)"}
MILES_PER_METER = 1 / 1609.344
TIMEOUT = 20


def geocode(query: str) -> dict | None:
    r = requests.get("https://nominatim.openstreetmap.org/search",
                     params={"q": query, "format": "json", "limit": 1},
                     headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    if not data:
        return None
    d = data[0]
    return {"name": d["display_name"], "lat": float(d["lat"]), "lon": float(d["lon"])}


def _osrm(coords: list[tuple[float, float]], alternatives: int = 0) -> list[dict]:
    """coords are (lon, lat). Returns raw OSRM route dicts."""
    path = ";".join(f"{lon},{lat}" for lon, lat in coords)
    r = requests.get(f"https://router.project-osrm.org/route/v1/driving/{path}",
                     params={"alternatives": alternatives, "overview": "full",
                             "geometries": "geojson"},
                     headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    data = r.json()
    if data.get("code") != "Ok":
        raise ValueError(f"OSRM error: {data.get('code')}")
    return data["routes"]


def fetch_routes(origin: dict, destination: dict) -> list[dict]:
    """Return up to 3 distinct routes. OSRM alternatives often returns
    only 2, so if needed we request extra routes via offset waypoints
    (perpendicular to the direct line at 1/3 and 2/3) and keep the most
    distinct ones. Duplicates (near-identical distance) are dropped."""
    o = (origin["lon"], origin["lat"]); d = (destination["lon"], destination["lat"])
    routes = _osrm([o, d], alternatives=3)
    seen = [round(r["distance"] / 1000) for r in routes]
    if len(routes) < 3:
        for frac, sign in [(0.5, 1), (0.5, -1), (0.33, 1), (0.66, -1)]:
            if len(routes) >= 3:
                break
            mid_lat = o[1] + (d[1] - o[1]) * frac
            mid_lon = o[0] + (d[0] - o[0]) * frac
            # perpendicular offset ~0.35 degrees, scaled by trip length
            dlat, dlon = d[1] - o[1], d[0] - o[0]
            length = math.hypot(dlat, dlon) or 1
            off = min(0.6, length * 0.18) * sign
            via = (mid_lon - dlat / length * off, mid_lat + dlon / length * off)
            try:
                extra = _osrm([o, via, d])
            except Exception:
                continue
            for r in extra:
                km = round(r["distance"] / 1000)
                if all(abs(km - s) > 3 for s in seen):
                    routes.append(r); seen.append(km)
                    break
    return routes[:3]


def haversine_miles(lat1, lon1, lat2, lon2) -> float:
    R = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1); dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def sample_checkpoints(coords: list[list[float]], spacing_miles: float,
                       total_miles: float) -> list[dict]:
    """Walk the polyline and emit a checkpoint every `spacing_miles`,
    always including origin and destination. coords are [lon, lat]."""
    points = [{"lat": coords[0][1], "lon": coords[0][0], "mile": 0.0}]
    travelled = 0.0
    next_at = spacing_miles
    for (lon1, lat1), (lon2, lat2) in zip(coords, coords[1:]):
        seg = haversine_miles(lat1, lon1, lat2, lon2)
        while seg > 0 and travelled + seg >= next_at:
            t = (next_at - travelled) / seg
            points.append({"lat": lat1 + (lat2 - lat1) * t,
                           "lon": lon1 + (lon2 - lon1) * t,
                           "mile": round(next_at, 1)})
            next_at += spacing_miles
        travelled += seg
    last = {"lat": coords[-1][1], "lon": coords[-1][0],
            "mile": round(total_miles, 1)}
    if points[-1]["mile"] < total_miles - 1:
        points.append(last)
    else:
        points[-1] = last
    return points


def fetch_weather(lat: float, lon: float) -> dict:
    """Hourly forecast arrays keyed by ISO hour string (UTC)."""
    r = requests.get("https://api.open-meteo.com/v1/forecast",
                     params={"latitude": lat, "longitude": lon,
                             "hourly": "wind_speed_10m,precipitation,snowfall",
                             "wind_speed_unit": "mph", "forecast_days": 7,
                             "timezone": "UTC"},
                     headers=UA, timeout=TIMEOUT)
    r.raise_for_status()
    h = r.json()["hourly"]
    return {t: {"wind_mph": w or 0.0,
                "rain_in_hr": (p or 0.0) / 25.4,
                "snow_in_hr": (s or 0.0) / 2.54}
            for t, w, p, s in zip(h["time"], h["wind_speed_10m"],
                                  h["precipitation"], h["snowfall"])}


def weather_at(forecast: dict, when: datetime) -> dict:
    """Nearest available hour; clamps to the forecast window edges."""
    key = when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00")
    if key in forecast:
        return forecast[key]
    keys = sorted(forecast)
    return forecast[keys[0] if key < keys[0] else keys[-1]]


def build_route(raw: dict, departure: datetime, load_lb: float,
                spacing_miles: float) -> dict:
    coords = raw["geometry"]["coordinates"]
    total_miles = raw["distance"] * MILES_PER_METER
    duration = raw["duration"]
    checkpoints = sample_checkpoints(coords, spacing_miles, total_miles)
    # ETA at a checkpoint assumes constant average speed along the route.
    for cp in checkpoints:
        frac = cp["mile"] / total_miles if total_miles else 0
        cp["eta"] = departure + timedelta(seconds=duration * frac)
    with ThreadPoolExecutor(max_workers=8) as pool:
        forecasts = list(pool.map(lambda c: fetch_weather(c["lat"], c["lon"]),
                                  checkpoints))
    for cp, fc in zip(checkpoints, forecasts):
        w = weather_at(fc, cp["eta"])
        risk = classify(w["wind_mph"], w["rain_in_hr"], w["snow_in_hr"], load_lb)
        cp.update({**{k: round(v, 3) for k, v in w.items()},
                   "risk_level": risk.level, "risk_label": risk.label,
                   "eta": cp["eta"].isoformat()})
    # Miles attributed to each checkpoint = spacing (last one takes remainder)
    miles_by_level = [0.0] * 5
    for i, cp in enumerate(checkpoints):
        seg = (checkpoints[i + 1]["mile"] - cp["mile"]) if i + 1 < len(checkpoints) \
            else max(0.0, total_miles - cp["mile"])
        miles_by_level[cp["risk_level"]] += seg
    avg_risk = (sum(cp["risk_level"] for cp in checkpoints) / len(checkpoints)
                if checkpoints else 0)
    return {
        "distance_miles": round(total_miles, 1),
        "duration_seconds": round(duration),
        "geometry": coords,
        "checkpoints": checkpoints,
        "summary": {
            "avg_risk": round(avg_risk, 2),
            "avg_risk_label": LEVELS[round(avg_risk)],
            "max_risk_label": LEVELS[max(c["risk_level"] for c in checkpoints)],
            "high_miles": round(miles_by_level[2], 1),
            "severe_miles": round(miles_by_level[3], 1),
            "no_travel_miles": round(miles_by_level[4], 1),
            "miles_by_level": [round(m, 1) for m in miles_by_level],
        },
    }


def heatmap_points(routes: list[dict], spacing_miles: float = 25) -> list[dict]:
    """Grid of corridor points with 0-48h hourly risk for the slider.
    Deduplicated on a ~0.25 degree grid to keep the payload small."""
    seen, points = set(), []
    for route in routes:
        for cp in sample_checkpoints(route["geometry"], spacing_miles,
                                     route["distance_miles"]):
            key = (round(cp["lat"] * 4), round(cp["lon"] * 4))
            if key not in seen:
                seen.add(key)
                points.append({"lat": cp["lat"], "lon": cp["lon"]})
    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    with ThreadPoolExecutor(max_workers=8) as pool:
        forecasts = list(pool.map(lambda p: fetch_weather(p["lat"], p["lon"]), points))
    for p, fc in zip(points, forecasts):
        hourly = []
        for h in range(49):
            w = weather_at(fc, now + timedelta(hours=h))
            hourly.append({"wind_mph": round(w["wind_mph"], 1),
                           "rain_in_hr": round(w["rain_in_hr"], 3),
                           "snow_in_hr": round(w["snow_in_hr"], 3)})
        p["hourly"] = hourly
    return points


def plan_trip(origin_q: str, dest_q: str, departure: datetime,
              load_lb: float, spacing_miles: float) -> dict:
    origin, destination = geocode(origin_q), geocode(dest_q)
    if not origin:
        raise ValueError(f"Could not find origin: {origin_q}")
    if not destination:
        raise ValueError(f"Could not find destination: {dest_q}")
    raw_routes = fetch_routes(origin, destination)
    with ThreadPoolExecutor(max_workers=3) as pool:
        routes = list(pool.map(
            lambda r: build_route(r, departure, load_lb, spacing_miles), raw_routes))
    for i, r in enumerate(routes):
        r["id"] = i
        r["name"] = f"Route {chr(65 + i)}"
    best = recommend(routes)
    return {"origin": origin, "destination": destination,
            "departure": departure.isoformat(), "load_lb": load_lb,
            "spacing_miles": spacing_miles, "routes": routes,
            "recommended_route_id": best,
            "heatmap": heatmap_points(routes)}
