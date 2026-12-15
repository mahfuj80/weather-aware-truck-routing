// Mirrors backend/routing/risk.py exactly (brief thresholds + load rules).
export const LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"];
export const COLORS = ["#22c55e", "#eab308", "#f97316", "#ef4444", "#7f1d1d"];
const windLevel = (w) => (w < 25 ? 0 : w < 35 ? 1 : w < 45 ? 2 : w < 55 ? 3 : 4);
const rainLevel = (r) => (r < 0.1 ? 0 : r < 0.25 ? 1 : r < 0.5 ? 2 : r <= 1 ? 3 : 4);
const snowLevel = (s) => (s < 0.5 ? 0 : s < 1 ? 1 : s < 2 ? 2 : s <= 3 ? 3 : 4);
export function classify(wind, rain, snow, loadLb) {
  let level = Math.max(windLevel(wind), rainLevel(rain), snowLevel(snow));
  if (wind >= 55) level = 4;
  else if (wind >= 45 && loadLb > 30000) level = 4;
  else if (wind >= 35 && loadLb > 40000) level = Math.max(level, 3);
  return level;
}
