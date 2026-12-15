# Weather-Aware Truck Routing

A React + Django web app that helps a truck driver choose the safest route
based on **weather, load weight and travel time**. Built by
**Mahfujur Rahman** for the Spotter Labs Full Stack Developer assessment.

Enter an origin, destination, departure date/time and load weight. The app
generates **3 route options**, samples the weather forecast at checkpoints
every **10 / 25 / 50 miles** (your choice) at the truck's **estimated
arrival time** at each checkpoint, scores every checkpoint with the risk
rules below, recommends the best route, and shows everything on a map with a
**0–48 hour weather heatmap** along the trip corridor.

![Screenshot placeholder](docs/screenshot.png)
<!-- TODO: replace with a real screenshot before submitting -->

## Quick start (Docker)

```bash
docker compose up --build
# Frontend: http://localhost:5173   Backend API: http://localhost:8000/api/health
```

## Local development (no Docker)

Backend (Django + DRF):

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python manage.py test routing        # risk-logic tests
python manage.py runserver 8000
```

Frontend (React + Vite, proxies `/api` to Django on :8000):

```bash
cd frontend
npm install
npm run dev                          # http://localhost:5173
npm run build                        # production build
```

## Architecture

```
frontend/  React (Vite) + Leaflet/OpenStreetMap
  src/App.jsx    form, route cards, map, checkpoint table, heatmap slider
  src/risk.js    client mirror of the risk rules (heatmap re-scoring)
backend/   Django + Django REST Framework
  routing/risk.py      pure risk classification + route recommendation (tested)
  routing/services.py  geocoding / routing / weather clients + orchestration
  routing/views.py     GET /api/health, GET /api/geocode?q=, POST /api/routes
```

All heavy lifting is server-side: one `POST /api/routes` geocodes both
places, fetches routes, samples checkpoints, pulls weather for each
checkpoint in parallel, scores risk, picks the recommendation and returns
the heatmap grid — so the frontend stays a thin, fast map UI.

### API choices (all free, no API key)

| Need | Service | Notes |
|---|---|---|
| Geocoding | Nominatim (OpenStreetMap) | place name → lat/lon |
| Routing | OSRM public server | `alternatives=3`, full GeoJSON geometry |
| Weather | Open-Meteo | hourly wind (mph), precipitation, snowfall |
| Map tiles | OpenStreetMap via Leaflet | |

OSRM alternatives sometimes returns only 2 routes. To always offer 3
options, the backend then requests additional routes through waypoints
offset perpendicular to the direct line and keeps the most distinct ones
(near-duplicate distances are dropped).

### Weather sampling & ETAs

Checkpoints are placed by walking the route polyline and interpolating a
point every N miles (origin and destination always included). A
checkpoint's ETA assumes constant average speed
(`departure + duration × mile/total_miles`), and the forecast hour nearest
that ETA is used — so a checkpoint 4 hours into the trip is scored with
the weather expected when the truck actually gets there, not "now".

Unit conversions from Open-Meteo: wind is requested directly in **mph**;
precipitation mm/hr → **inch/hr** (÷ 25.4); snowfall cm/hr → **inch/hr**
(÷ 2.54). Note: Open-Meteo `precipitation` is total precipitation (rain +
showers + snow water equivalent); it is used as the rain-rate proxy, while
the separate `snowfall` field drives the snow rule.

## Risk logic

Each checkpoint is classified per condition; the checkpoint risk is the
worst of the three, then load rules may escalate it.

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | <25 mph | 25–34 | 35–44 | 45–54 | ≥55 mph |
| Rain | <0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow | <0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

Load rules:

- ≥55 mph wind → **No Travel** for any load
- 45–54 mph + load > 30,000 lb → **No Travel**
- 35–44 mph + load > 40,000 lb → **Severe**

Each checkpoint "owns" the miles until the next checkpoint, giving
High / Severe / No Travel miles per route. The recommended route is chosen
by, in order: fewest Severe miles (No Travel miles counted with Severe,
since they are at least as bad), fewest High miles, lowest average risk,
shortest travel time.

The heatmap is a deduplicated grid of corridor points (every ~25 miles
along all routes), each with 49 hourly weather values (now → +48h). The
slider re-scores risk in the browser with the same rules and current load,
so scrubbing is instant with no extra API calls.

## API

`POST /api/routes`

```json
{
  "origin": "Chicago, IL",
  "destination": "St. Louis, MO",
  "departure": "2026-12-16T14:00:00Z",
  "load_lb": 35000,
  "spacing_miles": 25
}
```

Returns origin/destination, 3 routes (geometry, distance, duration,
checkpoints with mile/ETA/weather/risk, summary with avg/max risk and
miles per level), `recommended_route_id`, and the heatmap grid.

## Tests

```bash
cd backend && python manage.py test routing
```

Covers every wind/rain/snow threshold boundary, worst-condition-wins, all
three load rules (including exact 30,000 / 40,000 lb edges), recommendation
tie-breakers, and checkpoint spacing.

## Loom walkthrough script (5–10 min)

1. **Intro (30s)** — problem: safest route ≠ fastest route for a loaded truck.
2. **Demo (2m)** — Chicago → St. Louis, 35,000 lb, 25-mile checkpoints;
   show 3 routes, recommended badge, route cards (distance, ETA, max/avg
   risk, Severe miles).
3. **Map (1m)** — click checkpoints: mile, ETA, wind/rain/snow, risk color;
   switch routes; checkpoint table.
4. **Heatmap (1m)** — drag the 0–48h slider, explain corridor grid and
   instant client-side re-scoring.
5. **Load rules (1m)** — raise load above 40,000 lb / discuss 30k & 55 mph
   rules; show risk escalate.
6. **Code tour (2m)** — `risk.py` (pure, tested), `services.py`
   (OSRM alternatives + waypoint fallback, ETA-based weather sampling,
   unit conversions), `App.jsx` (Leaflet layers).
7. **Trade-offs & next steps (1m)** — constant-speed ETA assumption,
   precipitation proxy, OSRM demo-server limits; next: caching, truck
   restrictions (height/weight), departure-time optimizer.

## Assumptions & limitations

- Constant average speed for checkpoint ETAs (OSRM duration ÷ distance).
- Public OSRM/Nominatim demo servers: fine for assessment, rate-limited
  for production; swap in a hosted OSRM/Mapbox/GraphHopper for scale.
- No truck-specific restrictions (bridge height, hazmat) in OSRM car profile.
- Forecasts beyond Open-Meteo's window clamp to the nearest available hour.
