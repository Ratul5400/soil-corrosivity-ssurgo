import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import soilcorr as sc  # noqa: E402
from soilcorr import sample  # noqa: E402
from soilcorr.tenpoint import ph_points, redox_points, resistivity_points  # noqa: E402


class SDATests(unittest.TestCase):
    def test_rows_from_payload(self):
        payload = {"Table": [["pt", "mukey"], ["0", "411278"], ["1", "411279"]]}
        self.assertEqual(sc.rows_from_payload(payload), [{"pt": "0", "mukey": "411278"}, {"pt": "1", "mukey": "411279"}])
        self.assertEqual(sc.rows_from_payload({}), [])

    def test_point_query(self):
        sql = sc.mukeys_at_points_sql([(-93.6, 42.0), (-93.59, 42.0)])
        self.assertIn("SELECT 0 AS pt, mukey FROM SDA_Get_Mukey_from_intersection_with_WktWgs84('point(-93.6000000 42.0000000)')", sql)
        self.assertEqual(sql.count("UNION ALL"), 1)
        with self.assertRaises(ValueError):
            sc.mukeys_at_points_sql([(42.0, -93.6)])        # latitude and longitude swapped
        with self.assertRaises(ValueError):
            sc.mukeys_at_points_sql([])

    def test_map_unit_keys_must_be_digits(self):
        self.assertIn("IN ('1','22')", sc.components_sql(["22", "1", "22"]))
        for bad in (["1'; DROP TABLE x--"], ["abc"], []):
            with self.assertRaises(ValueError):
                sc.components_sql(bad)
            with self.assertRaises(ValueError):
                sc.horizons_sql(bad, 150)

    def test_client_posts_json_and_parses_rows(self):
        captured = {}

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(request, timeout):
            captured["body"] = json.loads(request.data.decode())
            captured["url"] = request.full_url
            return FakeResponse(json.dumps({"Table": [["mukey"], ["411278"]]}).encode())

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            rows = sc.SDAClient(pause=0).query("SELECT 1")
        self.assertEqual(rows, [{"mukey": "411278"}])
        self.assertEqual(captured["body"], {"format": "JSON+COLUMNNAME", "query": "SELECT 1"})
        self.assertEqual(captured["url"], sc.SDA_URL)

    def test_client_wraps_network_errors(self):
        def failing(request, timeout):
            raise urllib.error.URLError("no network")

        with mock.patch("urllib.request.urlopen", failing):
            with self.assertRaises(sc.SDAError):
                sc.SDAClient(pause=0).query("SELECT 1")


class MapUnitTests(unittest.TestCase):
    def setUp(self):
        client = sample.OfflineClient()
        keys = ["900001", "900002", "900003"]
        self.units, self.names = sc.build_components(
            client.query(sc.components_sql(keys)), client.query(sc.horizons_sql(keys, 150)), (50, 150)
        )

    def test_depth_weighted_ph(self):
        beta = next(c for c in self.units["900001"] if c.name == "Beta")
        self.assertAlmostEqual(beta.ph, (6.5 * 49 + 6.7 * 51) / 100)
        alpha = next(c for c in self.units["900001"] if c.name == "Alpha")
        self.assertAlmostEqual(alpha.ph, 6.8)               # the 0-30 cm horizon is above the range
        self.assertFalse(next(c for c in self.units["900001"] if c.name == "Gamma").major)

    def test_dominant_and_worst(self):
        a = sc.summarize_map_unit("900001", self.units["900001"], self.names["900001"])
        self.assertEqual(a.shares, {"Low": 70.0, "Moderate": 20.0, "High": 10.0})
        self.assertEqual((a.dominant, a.worst, a.rated_percent), ("Low", "High", 100.0))
        strict = sc.summarize_map_unit("900001", self.units["900001"], worst_min_percent=15.0)
        self.assertEqual(strict.worst, "Moderate")
        b = sc.summarize_map_unit("900002", self.units["900002"])
        self.assertEqual((b.dominant, b.worst, b.drainage), ("High", "High", "Poorly drained"))

    def test_weighted_properties(self):
        a = sc.summarize_map_unit("900001", self.units["900001"])
        expected_ph = (6.8 * 70 + 6.602 * 20 + 7.4 * 10) / 100
        self.assertAlmostEqual(a.ph, expected_ph, places=3)
        b = sc.summarize_map_unit("900002", self.units["900002"])
        self.assertAlmostEqual(b.ec_ds_m, 4.0)              # Epsilon has no EC, so only Delta counts

    def test_tie_goes_to_the_more_severe_rating(self):
        comps = [
            sc.Component("1", "a", "A", 50.0, True, "Low", None, None),
            sc.Component("1", "b", "B", 50.0, True, "High", None, None),
        ]
        self.assertEqual(sc.summarize_map_unit("1", comps).dominant, "High")

    def test_unrated_unit_and_concrete_field(self):
        c = sc.summarize_map_unit("900003", self.units["900003"])
        self.assertEqual((c.dominant, c.worst, c.rated_percent), (sc.NOT_RATED, sc.NOT_RATED, 0.0))
        a = sc.summarize_map_unit("900001", self.units["900001"], field_name="corcon")
        self.assertEqual(a.dominant, "Low")
        with self.assertRaises(ValueError):
            sc.summarize_map_unit("900001", self.units["900001"], field_name="other")


class TenPointTests(unittest.TestCase):
    def test_resistivity_bands(self):
        cases = [(1499, 10), (1500, 8), (1800, 8), (1801, 5), (2100, 5), (2101, 2), (2500, 2), (2501, 1), (3000, 1), (3001, 0)]
        for value, points in cases:
            self.assertEqual(resistivity_points(value), points, value)

    def test_redox_and_ph(self):
        self.assertEqual([redox_points(v) for v in (150, 100, 50, 49, 0, -1)], [0, 3.5, 3.5, 4, 4, 5])
        self.assertEqual([ph_points(v, "negative", 150) for v in (1.5, 3.0, 5.0, 7.0, 8.0, 9.0)], [5, 3, 0, 0, 0, 3])
        self.assertEqual(ph_points(7.0, "positive", 40), 3)
        self.assertEqual(ph_points(7.0, "positive", 150), 0)
        self.assertEqual(ph_points(8.0, "positive", 40), 0)

    def test_totals(self):
        benign = sc.ten_point(5000, 7.0, 150, "negative", "good")
        self.assertEqual((benign.total, benign.corrosive), (0, False))
        aggressive = sc.ten_point(1200, 7.0, 20, "positive", "poor")
        self.assertEqual(aggressive.points, {"resistivity": 10, "ph": 3, "redox": 4, "sulfides": 3.5, "moisture": 2})
        self.assertEqual((aggressive.total, aggressive.corrosive), (22.5, True))
        borderline = sc.ten_point(2000, 7.0, 60, "negative", "fair")
        self.assertEqual((borderline.total, borderline.corrosive), (9.5, False))

    def test_inputs_are_checked(self):
        with self.assertRaises(ValueError):
            sc.ten_point(2000, 7.0, 60, "some", "fair")
        with self.assertRaises(ValueError):
            sc.ten_point(-5, 7.0, 60, "negative", "fair")

    def test_moisture_from_drainage(self):
        self.assertEqual(sc.moisture_from_drainage("Poorly drained"), "poor")
        self.assertEqual(sc.moisture_from_drainage("Well drained"), "good")
        self.assertIsNone(sc.moisture_from_drainage(None))
        self.assertIsNone(sc.moisture_from_drainage("Unknown class"))


class RouteTests(unittest.TestCase):
    def test_distance_and_stations(self):
        self.assertAlmostEqual(sc.haversine_m(0, 0, 0, 1), 111195, delta=5)
        stations = sc.densify([(0.0, 0.0), (0.0, 0.01), (0.0, 0.02)], 500.0)
        self.assertEqual(len(stations), 6)                   # 0, 500 ... 2000, and the end near 2224 m
        self.assertAlmostEqual(stations[-1][0], 2223.9, delta=0.2)
        self.assertAlmostEqual(stations[-1][2], 0.02)
        self.assertAlmostEqual(stations[3][2], 1500 / 111195.08, places=6)
        with self.assertRaises(ValueError):
            sc.densify([(0, 0), (0, 0)], 10)

    def test_route_events_end_to_end(self):
        client = sample.OfflineClient()
        events, summaries = sc.route_soil_events(client, "R1", sample.EXAMPLE_ROUTE, step_m=50.0)
        values = [e[3] for e in events]
        self.assertEqual(values, ["900001", "900002", sc.NOT_MAPPED, "900003", "900001"])
        self.assertEqual(events[0][1], 0.0)
        for a, b in zip(events, events[1:]):
            self.assertAlmostEqual(a[2], b[1])
        self.assertEqual(sorted(summaries), ["900001", "900002", "900003"])

        dominant = sc.rating_events(events, summaries)
        self.assertEqual([e[3] for e in dominant], ["Low", "High", sc.NOT_MAPPED, sc.NOT_RATED, "Low"])
        worst = sc.rating_events(events, summaries, "worst")
        self.assertEqual([e[3] for e in worst], ["High", sc.NOT_MAPPED, sc.NOT_RATED, "High"])
        self.assertAlmostEqual(worst[0][2], events[1][2])    # the first two events merged

    def test_points_are_queried_in_batches(self):
        client = sample.OfflineClient()
        stations = sc.densify(sample.EXAMPLE_ROUTE, 50.0)
        sc.station_mukeys(client, stations, batch=25)
        self.assertEqual(len(client.queries), -(-len(stations) // 25))


if __name__ == "__main__":
    unittest.main()
