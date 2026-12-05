"""Build an assessment from route geometry and weather observations."""

from datetime import datetime, timedelta, timezone
from math import ceil
from math import cos, radians

from .providers import METERS_PER_MILE, ProviderError, distance_m, fetch_forecasts, weather_at
from .scoring import RISK_NAMES, Weather, classify, rank_key, risk_causes, summarize_segments


def point_at(vertices, distance_meters):
    if distance_meters <= 0:
        return dict(vertices[0])
    for index in range(1, len(vertices)):
        end = vertices[index]
        if end["distanceM"] >= distance_meters:
            start = vertices[index - 1]
            span = end["distanceM"] - start["distanceM"]
            ratio = (distance_meters - start["distanceM"]) / span if span else 0
            return {
                "lat": start["lat"] + ratio * (end["lat"] - start["lat"]),
                "lon": start["lon"] + ratio * (end["lon"] - start["lon"]),
                "distanceM": distance_meters,
                "durationS": start["durationS"] + ratio * (end["durationS"] - start["durationS"]),
            }
    return dict(vertices[-1])


def _checkpoint_distances(total_m, spacing_miles):
    spacing = spacing_miles * METERS_PER_MILE
    values = [0.0]
    next_distance = spacing
    while next_distance < total_m:
        values.append(next_distance)
        next_distance += spacing
    values.append(total_m)
    return values


def _geometry_between(vertices, start_m, end_m):
    start = point_at(vertices, start_m)
    end = point_at(vertices, end_m)
    middle = [[v["lat"], v["lon"]] for v in vertices if start_m < v["distanceM"] < end_m]
    return [[start["lat"], start["lon"]], *middle, [end["lat"], end["lon"]]]


def _corridor_cells(routes):
    """Cover each route end to end while bounding the number of forecast calls."""
    cells = []
    seen = set()
    max_stations = max(2, 120 // (len(routes) * 3))
    for route in routes:
        stations = max(2, min(max_stations, ceil(route["distanceM"] / (35 * METERS_PER_MILE)) + 1))
        for index in range(stations):
            p = point_at(route["vertices"], route["distanceM"] * index / (stations - 1))
            for offset in (-0.22, 0, 0.22):
                lat = p["lat"] + offset
                lon = p["lon"] - offset * 0.3 / max(0.3, cos(radians(p["lat"])))
                key = (round(lat, 1), round(lon, 1))
                if key not in seen:
                    seen.add(key)
                    cells.append({"lat": round(lat, 4), "lon": round(lon, 4)})
    return cells


def _demo_weather(lat, lon, when):
    # Deliberately synthetic. The UI labels every demo assessment as sample data.
    hour = int(when.timestamp() // 3600)
    wind = 47 if lat < 32.5 and lon > -97.2 else 38 if lon > -97.7 else 28
    if hour % 12 in (4, 5, 6):
        # A small western weather band makes the sample corridor change over time.
        wind += 8 if lon < -98.0 and 31.0 < lat < 32.1 else 2
    rain = 0.29 if lat > 32 and lon > -97.5 else 0.08
    return Weather(float(wind), rain, 0.0)


def _demo_routes():
    paths = [
        [(32.7767, -96.7970), (32.05, -96.98), (31.5493, -97.1467), (30.92, -97.38), (30.2672, -97.7431)],
        [(32.7767, -96.7970), (32.7555, -97.3308), (32.34, -97.39), (31.40, -97.42), (30.86, -97.56), (30.2672, -97.7431)],
        [(32.7767, -96.7970), (32.75, -97.80), (32.22, -98.20), (31.44, -98.18), (30.88, -98.08), (30.2672, -97.7431)],
    ]
    routes = []
    for index, coordinates in enumerate(paths):
        vertices = []
        cumulative = 0.0
        for point_index, (lat, lon) in enumerate(coordinates):
            if point_index:
                cumulative += distance_m(coordinates[point_index - 1], (lat, lon))
            vertices.append({"lat": lat, "lon": lon, "distanceM": cumulative, "durationS": 0.0})
        duration = [11800, 13700, 15100][index]
        for vertex in vertices:
            vertex["durationS"] = duration * vertex["distanceM"] / cumulative
        routes.append({"id": f"route-{index + 1}", "vertices": vertices, "distanceM": cumulative, "durationS": duration})
    return routes


def build_assessment(origin, destination, departure, load_lb, spacing_miles, routes, demo=False):
    route_checkpoints = []
    weather_points = []
    for route in routes:
        checkpoints = [point_at(route["vertices"], value) for value in _checkpoint_distances(route["distanceM"], spacing_miles)]
        route_checkpoints.append(checkpoints)
        weather_points.extend((point["lat"], point["lon"]) for point in checkpoints)

    cells = _corridor_cells(routes)
    weather_points.extend((cell["lat"], cell["lon"]) for cell in cells)
    forecasts = [] if demo else fetch_forecasts(weather_points)

    output_routes = []
    forecast_index = 0
    for route_index, route in enumerate(routes):
        points = route_checkpoints[route_index]
        output_points = []
        for point in points:
            eta = departure + timedelta(seconds=point["durationS"])
            weather = _demo_weather(point["lat"], point["lon"], eta) if demo else weather_at(forecasts[forecast_index], eta)
            forecast_index += 1
            risk = classify(weather, load_lb)
            output_points.append({
                "lat": point["lat"], "lon": point["lon"],
                "mile": round(point["distanceM"] / METERS_PER_MILE, 1),
                "eta": eta.isoformat(), "risk": risk,
                "causes": risk_causes(weather, load_lb),
                "weather": {"windMph": round(weather.wind_mph, 1), "rainInHr": round(weather.rain_in_hr, 2), "snowInHr": round(weather.snow_in_hr, 2)},
            })
        segments = []
        for index in range(len(points) - 1):
            risk = max(output_points[index]["risk"], output_points[index + 1]["risk"])
            miles = (points[index + 1]["distanceM"] - points[index]["distanceM"]) / METERS_PER_MILE
            segments.append({"miles": miles, "risk": risk, "geometry": _geometry_between(route["vertices"], points[index]["distanceM"], points[index + 1]["distanceM"])})
        summary = summarize_segments((segment["miles"], segment["risk"]) for segment in segments)
        output_routes.append({
            "id": route["id"], "name": f"Route {route_index + 1}",
            "distanceMiles": round(route["distanceM"] / METERS_PER_MILE, 1),
            "durationSeconds": round(route["durationS"]),
            "arrival": (departure + timedelta(seconds=route["durationS"])).isoformat(),
            "checkpoints": output_points,
            "segments": [{"miles": round(segment["miles"], 1), "risk": segment["risk"], "geometry": segment["geometry"]} for segment in segments],
            "summary": {key: value for key, value in summary.items() if not key.startswith("_")},
            "_rankSummary": summary,
        })

    eligible = sorted(
        (route for route in output_routes if route["summary"]["eligible"]),
        key=lambda route: rank_key(route["_rankSummary"], route["durationSeconds"]),
    )
    winner = eligible[0] if eligible else None
    if winner:
        winner_miles = winner["summary"]["milesByRisk"]
        recommendation = (
            f"{winner['name']} has {winner_miles['Severe']} Severe miles and "
            f"{winner_miles['High']} High miles across {winner['distanceMiles']} total miles "
            f"({winner_miles['Moderate']} Moderate)."
        )
        if len(eligible) > 1:
            next_route = eligible[1]
            next_miles = next_route["summary"]["milesByRisk"]
            recommendation += (
                f" {next_route['name']} has {next_miles['Severe']} Severe and "
                f"{next_miles['High']} High miles across {next_route['distanceMiles']} total miles "
                f"({next_miles['Moderate']} Moderate)."
            )
            if (
                winner["_rankSummary"]["_exactMiles"][3:5] == next_route["_rankSummary"]["_exactMiles"][3:5]
                and winner["distanceMiles"] < next_route["distanceMiles"]
                and winner_miles["Moderate"] > next_miles["Moderate"]
            ):
                saved = round(next_route["distanceMiles"] - winner["distanceMiles"], 1)
                extra_moderate = round(winner_miles["Moderate"] - next_miles["Moderate"], 1)
                recommendation += f" Choosing it saves {saved} miles despite {extra_moderate} additional Moderate miles."
        excluded = len(output_routes) - len(eligible)
        if excluded:
            recommendation += f" {excluded} route{'s' if excluded != 1 else ''} excluded for No Travel conditions."
    else:
        recommendation = "No route is recommended because each available route contains No Travel conditions. Try a later departure."
    for route in output_routes:
        route["recommended"] = winner is route
        route.pop("_rankSummary")

    first_hour = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    hours = [first_hour + timedelta(hours=index) for index in range(49)]
    heatmap = []
    for cell in cells:
        hourly = forecasts[forecast_index] if not demo else None
        forecast_index += 1
        risks = []
        causes = []
        conditions = []
        for hour in hours:
            try:
                weather = _demo_weather(cell["lat"], cell["lon"], hour) if demo else weather_at(hourly, hour)
                risks.append(classify(weather, load_lb))
                causes.append(risk_causes(weather, load_lb))
                conditions.append([round(weather.wind_mph, 1), round(weather.rain_in_hr, 2), round(weather.snow_in_hr, 2)])
            except ProviderError:
                risks.append(None)
                causes.append([])
                conditions.append(None)
        heatmap.append({"lat": cell["lat"], "lon": cell["lon"], "risks": risks, "causes": causes, "conditions": conditions})

    return {
        "mode": "demo" if demo else "live",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "origin": origin, "destination": destination,
        "departure": departure.isoformat(), "loadLb": load_lb, "spacingMiles": spacing_miles,
        "routes": output_routes,
        "recommendedRouteId": winner["id"] if winner else None,
        "recommendation": recommendation,
        "heatmap": {"hours": [hour.isoformat() for hour in hours], "cells": heatmap},
        "riskNames": RISK_NAMES,
        "note": "Sample routes and weather are illustrative; no live trip was assessed." if demo else "Forecasts are estimates. Cargo weight alone does not validate road weight limits.",
    }


def build_demo():
    departure = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=2)
    origin = {"label": "Dallas, Texas", "lat": 32.7767, "lon": -96.7970}
    destination = {"label": "Austin, Texas", "lat": 30.2672, "lon": -97.7431}
    return build_assessment(origin, destination, departure, 32000, 25, _demo_routes(), demo=True)
