"""External APIs. No provider response shapes escape this module."""

from bisect import bisect_left
from datetime import datetime, timezone
from math import asin, cos, isfinite, radians, sin, sqrt

import flexpolyline
import httpx

from .scoring import Weather

HERE_ROOT = "https://router.hereapi.com/v8/routes"
GEOCODE_ROOT = "https://geocode.search.hereapi.com/v1/geocode"
AUTOCOMPLETE_ROOT = "https://autocomplete.search.hereapi.com/v1/autocomplete"
WEATHER_ROOT = "https://api.open-meteo.com/v1/forecast"
METERS_PER_MILE = 1609.344


class ProviderError(Exception):
    pass


def distance_m(a, b):
    lat1, lon1 = map(radians, a)
    lat2, lon2 = map(radians, b)
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * asin(min(1, sqrt(h)))


def _get(url, params):
    try:
        response = httpx.get(url, params=params, timeout=25)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        # httpx exception strings include the URL, which may contain an API key.
        raise ProviderError(f"A map or forecast service returned HTTP {exc.response.status_code}.") from exc
    except (httpx.RequestError, ValueError) as exc:
        raise ProviderError("A map or forecast service could not respond. Try again shortly.") from exc


def geocode(place, api_key):
    data = _get(GEOCODE_ROOT, {"q": place, "apiKey": api_key, "limit": 1})
    items = data.get("items", [])
    if not items:
        raise ProviderError(f"Could not find a location for '{place}'. Try a city and state.")
    item = items[0]
    return {"label": item["title"], "lat": item["position"]["lat"], "lon": item["position"]["lng"]}


def suggest_locations(query, api_key):
    data = _get(AUTOCOMPLETE_ROOT, {"q": query, "apiKey": api_key, "limit": 5})
    return [item["title"] for item in data.get("items", []) if isinstance(item.get("title"), str)]


def _section_vertex_times(section, coordinates):
    """Use HERE action timings for checkpoint ETAs, then fall back to spans."""
    edge_lengths = [distance_m(coordinates[i], coordinates[i + 1]) for i in range(len(coordinates) - 1)]
    summary_duration = section.get("summary", {}).get("duration")

    def distribute(parts):
        offsets = [part.get("offset") for part in parts]
        if not parts or offsets[0] != 0:
            return None
        if not all(isinstance(offset, int) and 0 <= offset <= len(edge_lengths) for offset in offsets):
            return None
        if offsets != sorted(set(offsets)):
            return None
        if not all(isinstance(part.get("duration"), (int, float)) and isfinite(part["duration"]) and part["duration"] >= 0 for part in parts):
            return None
        if summary_duration is not None and abs(sum(part["duration"] for part in parts) - summary_duration) > 1:
            return None
        times = [0.0] * len(edge_lengths)
        for index, part in enumerate(parts):
            start = part["offset"]
            end = parts[index + 1]["offset"] if index + 1 < len(parts) else len(edge_lengths)
            length = sum(edge_lengths[start:end])
            if part["duration"] and not length:
                return None
            for edge in range(start, end):
                times[edge] = part["duration"] * edge_lengths[edge] / length if length else 0
        if any(length > 0 and duration <= 0 for length, duration in zip(edge_lengths, times)):
            return None
        return times

    edge_times = distribute(section.get("actions") or [])
    if edge_times is None:
        edge_times = distribute(section.get("spans") or [])
    if edge_times is None:
        length = sum(edge_lengths)
        duration = summary_duration or 0
        if length:
            edge_times = [duration * value / length for value in edge_lengths]
        else:
            edge_times = [0.0] * len(edge_lengths)
    return edge_lengths, edge_times


def _normalize_route(raw, index):
    vertices = []
    total_geometry_m = 0.0
    total_duration_s = 0.0
    total_provider_m = 0.0
    for section in raw.get("sections", []):
        try:
            coordinates = [tuple(point[:2]) for point in flexpolyline.decode(section["polyline"])]
        except (KeyError, ValueError, TypeError) as exc:
            raise ProviderError("The routing service returned invalid route geometry.") from exc
        if len(coordinates) < 2:
            continue
        lengths, times = _section_vertex_times(section, coordinates)
        total_provider_m += section.get("summary", {}).get("length", sum(lengths))
        if not vertices:
            vertices.append({"lat": coordinates[0][0], "lon": coordinates[0][1], "distanceM": 0.0, "durationS": 0.0})
        for edge, coordinate in enumerate(coordinates[1:]):
            total_geometry_m += lengths[edge]
            total_duration_s += times[edge]
            vertices.append({"lat": coordinate[0], "lon": coordinate[1], "distanceM": total_geometry_m, "durationS": total_duration_s})
    if len(vertices) < 2 or total_geometry_m <= 0 or total_duration_s <= 0 or not isfinite(total_duration_s):
        raise ProviderError("The routing service returned an unusable route.")
    # Geometry distances and provider distances differ slightly. Scale to the provider summary.
    scale = total_provider_m / total_geometry_m if total_provider_m else 1
    for vertex in vertices:
        vertex["distanceM"] *= scale
    return {"id": f"route-{index + 1}", "vertices": vertices, "distanceM": total_provider_m or total_geometry_m, "durationS": total_duration_s}


def _route_signature(route):
    """Compare paths at fixed distance fractions, independent of vertex density."""
    vertices = route["vertices"]
    distances = [vertex["distanceM"] for vertex in vertices]
    signature = []
    for fraction in range(17):
        target = route["distanceM"] * fraction / 16
        index = min(bisect_left(distances, target), len(vertices) - 1)
        if index == 0:
            point = vertices[0]
            lat, lon = point["lat"], point["lon"]
        else:
            start, end = vertices[index - 1], vertices[index]
            span = end["distanceM"] - start["distanceM"]
            ratio = (target - start["distanceM"]) / span if span else 0
            lat = start["lat"] + ratio * (end["lat"] - start["lat"])
            lon = start["lon"] + ratio * (end["lon"] - start["lon"])
        signature.append((round(lat, 2), round(lon, 2)))
    return signature


def route_options(origin, destination, departure, api_key):
    common = {
        "transportMode": "truck",
        "origin": f"{origin['lat']},{origin['lon']}",
        "destination": f"{destination['lat']},{destination['lon']}",
        "departureTime": departure.astimezone(timezone.utc).isoformat(),
        "return": "polyline,summary,actions",
        "spans": "duration,length",
        "apiKey": api_key,
    }
    responses = []
    for mode, alternatives in (("fast", 2), ("short", 0)):
        if len(responses) >= 3:
            break
        data = _get(HERE_ROOT, {**common, "routingMode": mode, "alternatives": alternatives})
        for raw in data.get("routes", []):
            route = _normalize_route(raw, len(responses))
            # Do not show the same corridor twice under different names.
            signature = _route_signature(route)
            if not any(existing["signature"] == signature for existing in responses):
                responses.append({**route, "signature": signature})
            if len(responses) == 3:
                break
    if not responses:
        raise ProviderError("No truck route was available for this trip.")
    for index, route in enumerate(responses):
        route["id"] = f"route-{index + 1}"
        route.pop("signature", None)
    return responses


def fetch_forecasts(points):
    """Return hourly series aligned with input points. Batch to keep URLs bounded."""
    forecasts = []
    for start in range(0, len(points), 25):
        batch = points[start:start + 25]
        params = {
            "latitude": ",".join(str(round(point[0], 5)) for point in batch),
            "longitude": ",".join(str(round(point[1], 5)) for point in batch),
            "hourly": "wind_speed_10m,rain,showers,snowfall",
            "wind_speed_unit": "mph",
            "timezone": "GMT",
            "timeformat": "unixtime",
            "forecast_days": 7,
        }
        data = _get(WEATHER_ROOT, params)
        items = data if isinstance(data, list) else [data]
        if len(items) != len(batch):
            raise ProviderError("The weather service returned incomplete location data.")
        for item in items:
            hourly = item.get("hourly", {})
            required = ("time", "wind_speed_10m", "rain", "showers", "snowfall")
            if not all(key in hourly for key in required):
                raise ProviderError("The weather service omitted a required forecast value.")
            if not hourly["time"] or any(len(hourly[key]) != len(hourly["time"]) for key in required[1:]):
                raise ProviderError("The weather service returned an incomplete hourly forecast.")
            if any(left >= right for left, right in zip(hourly["time"], hourly["time"][1:])):
                raise ProviderError("The weather service returned out-of-order forecast times.")
            forecasts.append(hourly)
    return forecasts


def weather_at(hourly, when):
    """Precipitation at an hour is the amount during the preceding hour."""
    timestamp = when.timestamp() if isinstance(when, datetime) else when
    index = bisect_left(hourly["time"], timestamp)
    if index >= len(hourly["time"]) or index == 0 and timestamp < hourly["time"][0]:
        raise ProviderError("The trip extends beyond the available weather forecast.")
    values = [hourly[key][index] for key in ("wind_speed_10m", "rain", "showers", "snowfall")]
    if any(value is None for value in values):
        raise ProviderError("The forecast has missing weather values at a checkpoint.")
    wind_mph, rain_mm, showers_mm, snow_cm = values
    if any(not isinstance(value, (int, float)) or not isfinite(value) or value < 0 for value in values):
        raise ProviderError("The forecast contains invalid weather values at a checkpoint.")
    return Weather(wind_mph, (rain_mm + showers_mm) / 25.4, snow_cm / 2.54)
