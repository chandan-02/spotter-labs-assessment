"""Pure weather risk and route ranking rules from the assessment brief."""

from dataclasses import dataclass
from math import isfinite
from typing import Iterable

RISK_NAMES = ("Low", "Moderate", "High", "Severe", "No Travel")


@dataclass(frozen=True)
class Weather:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float


def classify(weather: Weather, load_lb: float) -> int:
    """Return 0..4. The upper bound of a range belongs to the higher risk."""
    if any(not isfinite(value) or value < 0 for value in (weather.wind_mph, weather.rain_in_hr, weather.snow_in_hr, load_lb)):
        raise ValueError("Weather and load values must be finite and non-negative.")
    wind = weather.wind_mph
    rain = weather.rain_in_hr
    snow = weather.snow_in_hr

    wind_risk = 4 if wind >= 55 else 3 if wind >= 45 else 2 if wind >= 35 else 1 if wind >= 25 else 0
    rain_risk = 4 if rain > 1 else 3 if rain >= .5 else 2 if rain >= .25 else 1 if rain >= .1 else 0
    snow_risk = 4 if snow > 3 else 3 if snow >= 2 else 2 if snow >= 1 else 1 if snow >= .5 else 0

    if 45 <= wind < 55 and load_lb > 30000:
        wind_risk = 4
    elif 35 <= wind < 45 and load_lb > 40000:
        wind_risk = 3
    return max(wind_risk, rain_risk, snow_risk)


def risk_causes(weather: Weather, load_lb: float) -> list[str]:
    """Weather factors responsible for the highest risk at this location."""
    risk = classify(weather, load_lb)
    if risk == 0:
        return []
    factors = (
        ("Wind", Weather(weather.wind_mph, 0, 0)),
        ("Rain", Weather(0, weather.rain_in_hr, 0)),
        ("Snow", Weather(0, 0, weather.snow_in_hr)),
    )
    return [name for name, isolated in factors if classify(isolated, load_lb) == risk]


def summarize_segments(segments: Iterable[tuple[float, int]]) -> dict:
    """Segments are (miles, risk). No Travel makes a route ineligible."""
    miles = [0.0] * len(RISK_NAMES)
    for distance, risk in segments:
        miles[risk] += distance
    total = sum(miles)
    weighted = sum(index * value for index, value in enumerate(miles))
    return {
        "milesByRisk": {name: round(value, 1) for name, value in zip(RISK_NAMES, miles)},
        "averageRisk": round(weighted / total, 3) if total else 0,
        "eligible": miles[4] == 0,
        "worstRisk": max((index for index, value in enumerate(miles) if value > 0), default=0),
        "_exactMiles": miles,
        "_exactAverageRisk": weighted / total if total else 0,
    }


def rank_key(summary: dict, duration_seconds: float) -> tuple:
    miles = summary["_exactMiles"]
    # Severe and High exposure remain safety priorities. Among routes with equal
    # exposure to those risks, one Moderate mile costs 1.25 Low-risk miles.
    # A small Moderate improvement therefore cannot justify a large detour.
    adjusted_distance = sum(miles) + 0.25 * miles[1]
    return (miles[3], miles[2], adjusted_distance, duration_seconds)
