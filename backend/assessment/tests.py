from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import flexpolyline
from django.test import SimpleTestCase
from rest_framework.test import APIClient

from .engine import _corridor_cells, build_assessment, build_demo, point_at
from .providers import METERS_PER_MILE, ProviderError, _route_signature, _section_vertex_times, route_options, weather_at
from .scoring import Weather, classify, rank_key, risk_causes, summarize_segments


class RiskRulesTests(SimpleTestCase):
    def test_wind_thresholds_and_load_overrides(self):
        for wind, expected in [(24.99, 0), (25, 1), (34.99, 1), (35, 2), (44.99, 2), (45, 3), (54.99, 3), (55, 4)]:
            self.assertEqual(classify(Weather(wind, 0, 0), 10000), expected)
        self.assertEqual(classify(Weather(45, 0, 0), 30000), 3)
        self.assertEqual(classify(Weather(45, 0, 0), 30001), 4)
        self.assertEqual(classify(Weather(35, 0, 0), 40000), 2)
        self.assertEqual(classify(Weather(35, 0, 0), 40001), 3)

    def test_rain_and_snow_thresholds(self):
        for rain, expected in [(0.099, 0), (0.1, 1), (0.25, 2), (0.5, 3), (1.0, 3), (1.001, 4)]:
            self.assertEqual(classify(Weather(0, rain, 0), 0), expected)
        for snow, expected in [(0.49, 0), (0.5, 1), (1.0, 2), (2.0, 3), (3.0, 3), (3.01, 4)]:
            self.assertEqual(classify(Weather(0, 0, snow), 0), expected)

    def test_worst_condition_wins(self):
        self.assertEqual(classify(Weather(20, 0.3, 2.1), 0), 3)

    def test_causes_identify_all_factors_at_highest_risk(self):
        self.assertEqual(risk_causes(Weather(10, 0, 0), 0), [])
        self.assertEqual(risk_causes(Weather(45, .5, 0), 0), ["Wind", "Rain"])
        self.assertEqual(risk_causes(Weather(45, .5, 2), 30001), ["Wind"])
        self.assertEqual(risk_causes(Weather(10, 0, 2), 0), ["Snow"])

    def test_combined_weather_and_load_matrix(self):
        winds = [(0, 0), (25, 1), (35, 2), (45, 3), (55, 4)]
        rains = [(0, 0), (.1, 1), (.25, 2), (.5, 3), (1.01, 4)]
        snows = [(0, 0), (.5, 1), (1, 2), (2, 3), (3.01, 4)]
        for load in (0, 30000, 30001, 40001):
            for wind, wind_risk in winds:
                for rain, rain_risk in rains:
                    for snow, snow_risk in snows:
                        expected_wind = 4 if wind == 45 and load > 30000 else 3 if wind == 35 and load > 40000 else wind_risk
                        self.assertEqual(classify(Weather(wind, rain, snow), load), max(expected_wind, rain_risk, snow_risk))

    def test_invalid_values_cannot_become_low_risk(self):
        for value in (float('nan'), float('inf'), -1):
            with self.assertRaises(ValueError):
                classify(Weather(value, 0, 0), 0)


class RecommendationTests(SimpleTestCase):
    def test_severe_then_high_then_adjusted_distance_then_time(self):
        fast_risky = summarize_segments([(10, 3), (90, 0)])
        slow_safer = summarize_segments([(5, 3), (95, 2)])
        self.assertLess(rank_key(slow_safer, 99999), rank_key(fast_risky, 100))
        same_severe_less_high = summarize_segments([(5, 3), (10, 2), (85, 1)])
        self.assertLess(rank_key(same_severe_less_high, 99999), rank_key(slow_safer, 100))
        no_travel = summarize_segments([(2, 4), (98, 0)])
        self.assertFalse(no_travel["eligible"])
        lower_average = summarize_segments([(10, 1), (90, 0)])
        higher_average = summarize_segments([(20, 1), (80, 0)])
        self.assertLess(rank_key(lower_average, 99999), rank_key(higher_average, 100))
        self.assertLess(rank_key(lower_average, 100), rank_key(lower_average, 200))

    def test_small_moderate_improvement_does_not_justify_ten_mile_detour(self):
        longer = summarize_segments([(30, 1), (80, 0)])
        shorter = summarize_segments([(40, 1), (60, 0)])
        self.assertLess(rank_key(shorter, 99999), rank_key(longer, 100))

        much_less_moderate = summarize_segments([(10, 1), (100, 0)])
        mostly_moderate = summarize_segments([(80, 1), (20, 0)])
        self.assertLess(rank_key(much_less_moderate, 99999), rank_key(mostly_moderate, 100))

        all_moderate_shorter = summarize_segments([(100, 1)])
        all_moderate_longer = summarize_segments([(110, 1)])
        self.assertLess(rank_key(all_moderate_shorter, 99999), rank_key(all_moderate_longer, 100))

    def test_demo_has_three_routes_and_safe_winner(self):
        result = build_demo()
        self.assertEqual(len(result["routes"]), 3)
        self.assertEqual(result["recommendedRouteId"], "route-3")
        self.assertFalse(result["routes"][0]["summary"]["eligible"])
        self.assertEqual(len(result["heatmap"]["hours"]), 49)
        self.assertTrue(any(len(set(cell["risks"])) > 1 for cell in result["heatmap"]["cells"]))


class TimingTests(SimpleTestCase):
    def test_checkpoint_interpolates_position_and_arrival(self):
        vertices = [
            {"lat": 0, "lon": 0, "distanceM": 0, "durationS": 0},
            {"lat": 0, "lon": 2, "distanceM": 200, "durationS": 100},
        ]
        midpoint = point_at(vertices, 100)
        self.assertEqual(midpoint["lon"], 1)
        self.assertEqual(midpoint["durationS"], 50)

    def test_hourly_precipitation_uses_end_of_hour(self):
        hourly = {"time": [0, 3600, 7200], "wind_speed_10m": [10, 20, 30], "rain": [0, 25.4, 0], "showers": [0, 0, 0], "snowfall": [0, 0, 0]}
        weather = weather_at(hourly, datetime.fromtimestamp(1800, timezone.utc))
        self.assertEqual(weather.wind_mph, 20)
        self.assertEqual(weather.rain_in_hr, 1)
        with self.assertRaises(ProviderError):
            weather_at(hourly, datetime.fromtimestamp(10000, timezone.utc))

    def test_invalid_forecast_cannot_become_low_risk(self):
        hourly = {"time": [0, 3600], "wind_speed_10m": [10, float('nan')], "rain": [0, 0], "showers": [0, 0], "snowfall": [0, 0]}
        with self.assertRaises(ProviderError):
            weather_at(hourly, 3600)

    def test_rain_showers_and_snow_convert_to_inch_rates(self):
        hourly = {
            "time": [0, 3600],
            "wind_speed_10m": [0, 0],
            "rain": [0, 2.54],
            "showers": [0, 2.54],
            "snowfall": [0, 7.62],
        }
        weather = weather_at(hourly, 3600)
        self.assertAlmostEqual(weather.rain_in_hr, .2)
        self.assertAlmostEqual(weather.snow_in_hr, 3)
        self.assertEqual(classify(weather, 0), 3)


def synthetic_routes(*durations):
    routes = []
    for index, duration in enumerate(durations):
        lat = index * 5.0
        vertices = [
            {"lat": lat, "lon": 0, "distanceM": 0, "durationS": 0},
            {"lat": lat, "lon": 1, "distanceM": 50 * METERS_PER_MILE, "durationS": duration / 2},
            {"lat": lat, "lon": 2, "distanceM": 100 * METERS_PER_MILE, "durationS": duration},
        ]
        routes.append({"id": f"route-{index + 1}", "vertices": vertices, "distanceM": 100 * METERS_PER_MILE, "durationS": duration})
    return routes


class AssessmentScenarios(SimpleTestCase):
    def setUp(self):
        self.departure = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=2)
        self.origin = {"label": "Start", "lat": 0, "lon": 0}
        self.destination = {"label": "End", "lat": 0, "lon": 2}

    def assess(self, routes, load, spacing=50):
        return build_assessment(self.origin, self.destination, self.departure, load, spacing, routes, demo=True)

    @patch('assessment.engine._demo_weather')
    def test_recommends_shorter_route_when_moderate_difference_is_small(self, weather):
        weather.side_effect = lambda lat, lon, when: Weather(28, 0, 0) if (lat < 2 and lon < .19) or (lat > 2 and lon < .31) else Weather(10, 0, 0)
        routes = []
        for index, (lat, miles) in enumerate(((0, 110), (5, 100))):
            routes.append({
                'id': f'route-{index + 1}', 'distanceM': miles * METERS_PER_MILE,
                'durationS': miles * 60,
                'vertices': [
                    {'lat': lat, 'lon': 0, 'distanceM': 0, 'durationS': 0},
                    {'lat': lat, 'lon': 1, 'distanceM': miles * METERS_PER_MILE, 'durationS': miles * 60},
                ],
            })
        result = self.assess(routes, 0, spacing=10)
        self.assertEqual(result['routes'][0]['summary']['milesByRisk']['Moderate'], 30)
        self.assertEqual(result['routes'][1]['summary']['milesByRisk']['Moderate'], 40)
        self.assertEqual(result['recommendedRouteId'], 'route-2')
        self.assertIn('Choosing it saves 10.0 miles despite 10.0 additional Moderate miles.', result['recommendation'])

    @patch('assessment.engine._demo_weather')
    def test_load_boundary_changes_recommendation(self, weather):
        weather.side_effect = lambda lat, lon, when: Weather(45, 0, 0) if lat < 2 else Weather(20, .6, 0)
        routes = synthetic_routes(3600, 7200)
        at_boundary = self.assess(routes, 30000)
        above_boundary = self.assess(routes, 30001)
        self.assertEqual(at_boundary['recommendedRouteId'], 'route-1')
        self.assertEqual(above_boundary['recommendedRouteId'], 'route-2')
        self.assertEqual(above_boundary['routes'][0]['summary']['milesByRisk']['No Travel'], 100)

    @patch('assessment.engine._demo_weather', return_value=Weather(55, 0, 0))
    def test_every_route_no_travel_has_no_recommendation(self, _weather):
        result = self.assess(synthetic_routes(3600, 7200, 9000), 0)
        self.assertIsNone(result['recommendedRouteId'])
        self.assertFalse(any(route['recommended'] for route in result['routes']))

    @patch('assessment.engine._demo_weather')
    def test_checkpoint_risk_is_assigned_to_adjacent_miles(self, weather):
        weather.side_effect = lambda lat, lon, when: Weather(35, 0, 0) if .9 <= lon <= 1.1 else Weather(0, 0, 0)
        result = self.assess(synthetic_routes(3600), 0)
        self.assertEqual([point['risk'] for point in result['routes'][0]['checkpoints']], [0, 2, 0])
        self.assertEqual(result['routes'][0]['summary']['milesByRisk']['High'], 100)

    @patch('assessment.engine._demo_weather', return_value=Weather(10, 0, 0))
    def test_each_spacing_covers_the_whole_route(self, _weather):
        for spacing, count in ((10, 11), (25, 5), (50, 3)):
            result = self.assess(synthetic_routes(3600), 0, spacing)
            route = result['routes'][0]
            self.assertEqual(len(route['checkpoints']), count)
            self.assertEqual(route['checkpoints'][-1]['mile'], 100)
            self.assertEqual(sum(segment['miles'] for segment in route['segments']), 100)

    @patch('assessment.engine._demo_weather')
    def test_weather_uses_checkpoint_arrival_not_departure(self, weather):
        weather.side_effect = lambda lat, lon, when: Weather(45, 0, 0) if when >= self.departure + timedelta(hours=1) else Weather(10, 0, 0)
        result = self.assess(synthetic_routes(7200), 0)
        self.assertEqual([point['risk'] for point in result['routes'][0]['checkpoints']], [0, 3, 3])
        self.assertEqual(result['routes'][0]['summary']['milesByRisk']['Severe'], 100)

    @patch('assessment.engine._demo_weather')
    def test_severe_corridor_hour_does_not_inflate_safe_route_miles(self, weather):
        weather.side_effect = lambda lat, lon, when: Weather(45, 0, 0) if when < self.departure else Weather(10, 0, 0)
        result = self.assess(synthetic_routes(3600), 0)
        route = result['routes'][0]
        self.assertEqual(route['summary']['milesByRisk']['Severe'], 0)
        self.assertEqual(route['summary']['milesByRisk']['High'], 0)
        self.assertTrue(any(cell['risks'][0] == 3 and cell['causes'][0] == ['Wind'] for cell in result['heatmap']['cells']))
        self.assertEqual(route['checkpoints'][0]['causes'], [])

    @patch('assessment.engine._demo_weather')
    def test_route_etas_change_weather_risk_and_recommendation(self, weather):
        storm_start = self.departure + timedelta(minutes=15)
        storm_end = self.departure + timedelta(minutes=45)
        weather.side_effect = lambda lat, lon, when: Weather(35, 0, 0) if storm_start <= when < storm_end else Weather(10, 0, 0)

        result = self.assess(synthetic_routes(3600, 7200), 0)
        fast, slow = result['routes']
        self.assertEqual(fast['checkpoints'][1]['eta'], (self.departure + timedelta(minutes=30)).isoformat())
        self.assertEqual(slow['checkpoints'][1]['eta'], (self.departure + timedelta(hours=1)).isoformat())
        self.assertEqual(fast['checkpoints'][1]['risk'], 2)
        self.assertEqual(slow['checkpoints'][1]['risk'], 0)
        self.assertEqual(result['recommendedRouteId'], slow['id'])

    def test_long_alternatives_all_get_corridor_coverage(self):
        routes = []
        for index, lat in enumerate((0.0, 5.0, 10.0)):
            routes.append({"distanceM": 1000000, "vertices": [
                {"lat": lat, "lon": 0, "distanceM": 0, "durationS": 0},
                {"lat": lat, "lon": 10, "distanceM": 1000000, "durationS": 36000},
            ]})
        cells = _corridor_cells(routes)
        self.assertLessEqual(len(cells), 120)
        for lat in (0, 5, 10):
            band = [cell for cell in cells if abs(cell['lat'] - lat) < 1]
            self.assertGreaterEqual(len(band), 30)
            self.assertLess(min(cell['lon'] for cell in band), .5)
            self.assertGreater(max(cell['lon'] for cell in band), 9.5)


class RoutingAdapterTests(SimpleTestCase):
    @patch("assessment.providers._get")
    def test_here_sections_become_three_timed_routes(self, get):
        start, finish = (32.7, -96.8), (30.2, -97.7)
        raw_routes = []
        for middle in ((31.5, -97.1), (31.5, -97.5), (31.5, -98.0)):
            raw_routes.append({"sections": [{
                "polyline": flexpolyline.encode([start, middle, finish]),
                "summary": {"length": 300000, "duration": 10800},
                "spans": [{"offset": 0, "duration": 10800}],
                "actions": [
                    {"offset": 0, "duration": 3600},
                    {"offset": 1, "duration": 7200},
                    {"offset": 2, "duration": 0},
                ],
            }]})
        get.return_value = {"routes": raw_routes}
        origin = {"lat": start[0], "lon": start[1]}
        destination = {"lat": finish[0], "lon": finish[1]}
        routes = route_options(origin, destination, datetime.now(timezone.utc), "test-key")
        self.assertEqual(len(routes), 3)
        self.assertEqual(routes[0]["durationS"], 10800)
        self.assertEqual(routes[0]["vertices"][1]["durationS"], 3600)
        self.assertEqual(routes[0]["distanceM"], 300000)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[1]["return"], "polyline,summary,actions")

    def test_incomplete_span_data_falls_back_to_section_duration(self):
        coordinates = [(0, 0), (0, 1), (0, 2)]
        section = {'summary': {'duration': 7200}, 'spans': [{'offset': 1, 'duration': 3600}]}
        _lengths, times = _section_vertex_times(section, coordinates)
        self.assertEqual(round(sum(times)), 7200)
        self.assertGreater(times[0], 0)

    def test_route_signature_ignores_vertex_density(self):
        sparse = synthetic_routes(3600)[0]
        dense = {**sparse, 'vertices': [
            sparse['vertices'][0],
            {'lat': 0, 'lon': .5, 'distanceM': 25 * METERS_PER_MILE, 'durationS': 900},
            sparse['vertices'][1],
            {'lat': 0, 'lon': 1.5, 'distanceM': 75 * METERS_PER_MILE, 'durationS': 2700},
            sparse['vertices'][2],
        ]}
        self.assertEqual(_route_signature(sparse), _route_signature(dense))


class ApiTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()

    def test_demo_endpoint_and_configured_state(self):
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        response = self.client.get("/api/assessments/demo")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["mode"], "demo")

    @patch("assessment.views.settings.HERE_API_KEY", "test-key")
    @patch("assessment.providers._get")
    def test_location_suggestions_return_clickable_labels(self, get):
        get.return_value = {"items": [
            {"title": "Jammu, Jammu & Kashmir, India"},
            {"title": "Jammu Airport, India"},
        ]}
        response = self.client.get("/api/locations/suggest", {"q": "Jamm"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["items"], [
            "Jammu, Jammu & Kashmir, India", "Jammu Airport, India",
        ])
        self.assertEqual(get.call_args.args[1]["q"], "Jamm")
        self.assertEqual(get.call_args.args[1]["apiKey"], "test-key")

    @patch("assessment.views.settings.HERE_API_KEY", "test-key")
    @patch("assessment.providers._get")
    def test_location_suggestions_skip_short_queries(self, get):
        response = self.client.get("/api/locations/suggest", {"q": "J"})
        self.assertEqual(response.data, {"items": []})
        get.assert_not_called()

    @patch("assessment.views.settings.HERE_API_KEY", "")
    def test_live_endpoint_explains_missing_key(self):
        response = self.client.post("/api/assessments", {
            "origin": "Dallas, TX", "destination": "Austin, TX",
            "departure": datetime.now(timezone.utc).isoformat(), "loadLb": 32000,
            "spacingMiles": 25,
        }, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertIn("HERE_API_KEY", response.data["detail"])

    @patch("assessment.views.settings.HERE_API_KEY", "test-key")
    @patch("assessment.views.geocode")
    @patch("assessment.views.route_options")
    @patch("assessment.engine.fetch_forecasts")
    def test_live_endpoint_scores_forecasts_at_checkpoints(self, forecasts, routes, geocode):
        geocode.side_effect = [
            {"label": "Start", "lat": 0, "lon": 0},
            {"label": "End", "lat": 0, "lon": 2},
        ]
        routes.return_value = synthetic_routes(3600, 7200)
        first_hour = int(datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp())

        def forecast_for(points):
            times = [first_hour + hour * 3600 for hour in range(168)]
            series = []
            for lat, _lon in points:
                dangerous_wind = lat < 2
                series.append({
                    "time": times,
                    "wind_speed_10m": [45 if dangerous_wind else 20] * len(times),
                    "rain": [0 if dangerous_wind else 15.24] * len(times),
                    "showers": [0] * len(times),
                    "snowfall": [0] * len(times),
                })
            return series

        forecasts.side_effect = forecast_for
        response = self.client.post("/api/assessments", {
            "origin": "Start", "destination": "End",
            "departure": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
            "loadLb": 30001, "spacingMiles": 50,
        }, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["mode"], "live")
        self.assertEqual(response.data["recommendedRouteId"], "route-2")
        self.assertEqual(response.data["routes"][0]["summary"]["milesByRisk"]["No Travel"], 100)
        self.assertEqual(response.data["routes"][1]["checkpoints"][0]["weather"]["rainInHr"], .6)
        self.assertEqual(len(response.data["heatmap"]["hours"]), 49)

    @patch("assessment.views.settings.HERE_API_KEY", "test-key")
    @patch("assessment.views.geocode")
    @patch("assessment.views.route_options")
    def test_different_names_for_same_place_are_rejected(self, routes, geocode):
        geocode.side_effect = [
            {"label": "Dallas", "lat": 32.7767, "lon": -96.7970},
            {"label": "Dallas, Texas", "lat": 32.7767, "lon": -96.7970},
        ]
        response = self.client.post("/api/assessments", {
            "origin": "Dallas", "destination": "Dallas, Texas",
            "departure": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat(),
            "loadLb": 10000, "spacingMiles": 25,
        }, format="json")
        self.assertEqual(response.status_code, 400)
        routes.assert_not_called()
