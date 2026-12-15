import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { LEVELS, COLORS, classify } from "./risk";

const ROUTE_COLORS = ["#2563eb", "#9333ea", "#0891b2"];
const fmtDuration = (s) => `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`;
const fmtTime = (iso) =>
  new Date(iso).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

function defaultDeparture() {
  const d = new Date(Date.now() + 3600e3);
  d.setMinutes(0, 0, 0);
  return d.toISOString().slice(0, 16);
}

export default function App() {
  const [form, setForm] = useState({
    origin: "Chicago, IL", destination: "St. Louis, MO",
    departure: defaultDeparture(), load_lb: 35000, spacing_miles: 25,
  });
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState(0);
  const [hour, setHour] = useState(0);
  const [showHeat, setShowHeat] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const mapRef = useRef(null);
  const layersRef = useRef(null);

  useEffect(() => {
    if (!mapRef.current) {
      mapRef.current = L.map("map").setView([39.5, -89], 6);
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: "&copy; OpenStreetMap contributors",
      }).addTo(mapRef.current);
      layersRef.current = L.layerGroup().addTo(mapRef.current);
    }
  }, []);

  useEffect(() => {
    if (!data || !mapRef.current) return;
    const group = layersRef.current;
    group.clearLayers();
    const bounds = [];
    if (showHeat) {
      for (const p of data.heatmap) {
        const w = p.hourly[hour];
        const level = classify(w.wind_mph, w.rain_in_hr, w.snow_in_hr, data.load_lb);
        L.circle([p.lat, p.lon], {
          radius: 22000, color: COLORS[level], weight: 0,
          fillColor: COLORS[level], fillOpacity: 0.35,
        }).bindTooltip(
          `+${hour}h · ${LEVELS[level]}<br/>Wind ${w.wind_mph} mph · Rain ${w.rain_in_hr} in/hr · Snow ${w.snow_in_hr} in/hr`
        ).addTo(group);
      }
    }
    data.routes.forEach((route, i) => {
      const latlngs = route.geometry.map(([lon, lat]) => [lat, lon]);
      bounds.push(...latlngs);
      L.polyline(latlngs, {
        color: ROUTE_COLORS[i % 3], weight: i === selected ? 6 : 3,
        opacity: i === selected ? 0.95 : 0.45,
      }).bindTooltip(`${route.name}: ${route.distance_miles} mi · ${fmtDuration(route.duration_seconds)}`)
        .on("click", () => setSelected(i)).addTo(group);
      if (i === selected) {
        for (const cp of route.checkpoints) {
          L.circleMarker([cp.lat, cp.lon], {
            radius: 7, color: "#fff", weight: 2,
            fillColor: COLORS[cp.risk_level], fillOpacity: 1,
          }).bindPopup(
            `<b>Mile ${cp.mile} — ${cp.risk_label}</b><br/>ETA ${fmtTime(cp.eta)}<br/>` +
            `Wind ${cp.wind_mph} mph<br/>Rain ${cp.rain_in_hr} in/hr<br/>Snow ${cp.snow_in_hr} in/hr`
          ).addTo(group);
        }
      }
    });
    L.marker([data.origin.lat, data.origin.lon]).bindPopup(`Origin: ${data.origin.name}`).addTo(group);
    L.marker([data.destination.lat, data.destination.lon]).bindPopup(`Destination: ${data.destination.name}`).addTo(group);
    if (bounds.length) mapRef.current.fitBounds(bounds, { padding: [30, 30] });
  }, [data, selected, hour, showHeat]);

  async function submit(e) {
    e.preventDefault();
    setLoading(true); setError("");
    try {
      const res = await fetch("/api/routes", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...form, load_lb: Number(form.load_lb),
          spacing_miles: Number(form.spacing_miles),
          departure: new Date(form.departure).toISOString() }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.error || `Request failed (${res.status})`);
      setData(json);
      setSelected(json.recommended_route_id);
      setHour(0);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  return (
    <div className="layout">
      <aside>
        <h1>🚚 Weather-Aware Truck Routing</h1>
        <p className="sub">Safest route by weather risk, load weight and travel time.</p>
        <form onSubmit={submit}>
          <label>Origin<input value={form.origin} onChange={set("origin")} required /></label>
          <label>Destination<input value={form.destination} onChange={set("destination")} required /></label>
          <label>Departure<input type="datetime-local" value={form.departure} onChange={set("departure")} required /></label>
          <label>Load weight (lb)<input type="number" min="0" step="500" value={form.load_lb} onChange={set("load_lb")} required /></label>
          <label>Weather checkpoints every
            <select value={form.spacing_miles} onChange={set("spacing_miles")}>
              <option value={10}>10 miles</option>
              <option value={25}>25 miles</option>
              <option value={50}>50 miles</option>
            </select>
          </label>
          <button disabled={loading}>{loading ? "Checking routes & weather…" : "Find safest route"}</button>
        </form>
        {error && <p className="error">{error}</p>}

        {data && (
          <>
            <h2>Route options</h2>
            {data.routes.map((r, i) => (
              <button key={r.id} className={`card ${i === selected ? "active" : ""}`}
                onClick={() => setSelected(i)}>
                <b style={{ color: ROUTE_COLORS[i % 3] }}>{r.name}</b>
                {i === data.recommended_route_id && <span className="badge">★ Recommended</span>}
                <span>{r.distance_miles} mi · {fmtDuration(r.duration_seconds)} · ETA {fmtTime(r.checkpoints.at(-1).eta)}</span>
                <span>Max risk: <b style={{ color: COLORS[LEVELS.indexOf(r.summary.max_risk_label)] }}>{r.summary.max_risk_label}</b>
                  {" "}· Avg {r.summary.avg_risk_label} ({r.summary.avg_risk})</span>
                <span>High {r.summary.high_miles} mi · Severe {r.summary.severe_miles} mi · No Travel {r.summary.no_travel_miles} mi</span>
              </button>
            ))}
            <h2>Weather heatmap</h2>
            <label className="row">
              <input type="checkbox" checked={showHeat} onChange={(e) => setShowHeat(e.target.checked)} />
              Show corridor heatmap
            </label>
            <label>Forecast +{hour}h {hour === 0 ? "(now)" : ""}
              <input type="range" min="0" max="48" value={hour}
                onChange={(e) => setHour(Number(e.target.value))} />
            </label>
            <div className="legend">
              {LEVELS.map((l, i) => (
                <span key={l}><i style={{ background: COLORS[i] }} />{l}</span>
              ))}
            </div>
            <h2>{data.routes[selected].name} checkpoints</h2>
            <div className="table-wrap">
              <table>
                <thead><tr><th>Mile</th><th>ETA</th><th>Wind</th><th>Rain</th><th>Snow</th><th>Risk</th></tr></thead>
                <tbody>
                  {data.routes[selected].checkpoints.map((cp, i) => (
                    <tr key={i}>
                      <td>{cp.mile}</td><td>{fmtTime(cp.eta)}</td>
                      <td>{cp.wind_mph} mph</td><td>{cp.rain_in_hr}</td><td>{cp.snow_in_hr}</td>
                      <td><b style={{ color: COLORS[cp.risk_level] }}>{cp.risk_label}</b></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </aside>
      <main><div id="map" /></main>
    </div>
  );
}
