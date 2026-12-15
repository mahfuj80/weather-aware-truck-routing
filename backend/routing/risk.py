"""Weather risk classification — exact thresholds from the assessment brief.

Levels: 0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel.
Each condition (wind / rain / snow) is classified independently and the
checkpoint risk is the worst of the three, then load rules may escalate it.
"""
from dataclasses import dataclass

LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"]
LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = range(5)


def wind_level(wind_mph: float) -> int:
    if wind_mph < 25: return LOW
    if wind_mph < 35: return MODERATE      # 25-34
    if wind_mph < 45: return HIGH          # 35-44
    if wind_mph < 55: return SEVERE        # 45-54
    return NO_TRAVEL                       # >= 55


def rain_level(rain_in_per_hr: float) -> int:
    if rain_in_per_hr < 0.10: return LOW
    if rain_in_per_hr < 0.25: return MODERATE   # 0.10-0.25
    if rain_in_per_hr < 0.50: return HIGH       # 0.25-0.50
    if rain_in_per_hr <= 1.00: return SEVERE    # 0.50-1.00
    return NO_TRAVEL                            # > 1.00


def snow_level(snow_in_per_hr: float) -> int:
    if snow_in_per_hr < 0.5: return LOW
    if snow_in_per_hr < 1.0: return MODERATE    # 0.5-1.0
    if snow_in_per_hr < 2.0: return HIGH        # 1.0-2.0
    if snow_in_per_hr <= 3.0: return SEVERE     # 2.0-3.0
    return NO_TRAVEL                            # > 3.0


@dataclass(frozen=True)
class RiskResult:
    level: int
    label: str
    wind_level: int
    rain_level: int
    snow_level: int
    load_escalated: bool


def classify(wind_mph: float, rain_in_hr: float, snow_in_hr: float,
             load_lb: float) -> RiskResult:
    """Classify one checkpoint, applying the load rules from the brief."""
    wl, rl, sl = wind_level(wind_mph), rain_level(rain_in_hr), snow_level(snow_in_hr)
    level = max(wl, rl, sl)
    escalated = False
    # Load rules (wind-driven, per brief):
    if wind_mph >= 55:
        escalated = level != NO_TRAVEL
        level = NO_TRAVEL                      # any load
    elif 45 <= wind_mph < 55 and load_lb > 30_000:
        escalated = level != NO_TRAVEL
        level = NO_TRAVEL
    elif 35 <= wind_mph < 45 and load_lb > 40_000:
        if level < SEVERE:
            escalated = True
        level = max(level, SEVERE)
    return RiskResult(level, LEVELS[level], wl, rl, sl, escalated)


def recommend(routes: list[dict]) -> int:
    """Index of best route: fewest Severe+NoTravel miles, then fewest High
    miles, then lowest average risk, then shortest travel time.

    The brief says "fewest Severe miles" — No Travel miles are at least as
    bad as Severe, so they are counted together in the first criterion.
    """
    def key(r):
        s = r["summary"]
        return (s["severe_miles"] + s["no_travel_miles"], s["high_miles"],
                s["avg_risk"], r["duration_seconds"])
    return min(range(len(routes)), key=lambda i: key(routes[i]))
