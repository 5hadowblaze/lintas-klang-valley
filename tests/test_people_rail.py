"""Rebuild the observed rail file and test its source/geometry reconciliation."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.people_rail import build, build_pairs, gate_code, resolve


class DayEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "public/data/people-rail.json").read_text())
        cls.stations = cls.data["stations"]
        cls.index = {s["id"]: i for i, s in enumerate(cls.stations)}

    def test_locked_sources_reproduce_checked_in_observations(self):
        self.assertEqual(build(ROOT), self.data)

    def test_exact_one_hour_and_daily_gates_both_directions(self):
        hourly = {tuple(row[:-1]): row[-1] for row in self.data["hourly"]}
        daily = {tuple(row[:-1]): row[-1] for row in self.data["daily"]}
        self.assertEqual(hourly[self.index["ktmb:17800"], self.index["ktmb:19100"], 8], 117)
        k, a = self.index["rkl:KJ10"], self.index["rkl:KJ9"]
        self.assertEqual(daily[k, a], 3106)
        self.assertEqual(daily[a, k], 2792)
        self.assertEqual(daily[self.index["rkl:AG1"], self.index["rkl:KJ1"]], 0)
        self.assertEqual(daily[self.index["rkl:AG1"], self.index["rkl:AG1"]], 114)
        self.assertFalse(any(key[2] == 3 for key in hourly))

    def test_distinct_setia_station_locations_and_coverage(self):
        seri = self.stations[self.index["ktmb:53500"]]
        jaya = self.stations[self.index["ktmb:53600"]]
        self.assertEqual(seri["coordinateAudit"]["originalGtfs"], jaya["coordinateAudit"]["originalGtfs"])
        self.assertEqual((seri["lon"], seri["lat"]), (101.6219044, 3.0845354))
        self.assertEqual((jaya["lon"], jaya["lat"]), (101.61143, 3.083373))
        self.assertEqual(seri["coordinateAudit"]["osmStopArea"], 9985650)
        self.assertEqual(jaya["coordinateAudit"]["osmStopArea"], 9985649)
        self.assertEqual(seri["coordinateAudit"]["osmStops"][0]["id"], 6762842359)
        self.assertEqual((seri["zone"], jaya["zone"]), ("petaling-jaya", "petaling-jaya"))
        self.assertEqual(len({(s["lon"], s["lat"]) for s in self.stations}), len(self.stations))
        rapid = self.data["coverage"]["daily"]["inventory"]
        self.assertEqual(rapid["regionalCodes"], 160)
        self.assertEqual(len(rapid["codesWithoutOD"]), 14)
        self.assertTrue(all(s["sameNamedObservedCode"] in self.index and s["distanceM"] <= 58
                            for s in rapid["codesWithoutOD"]))
        self.assertEqual(sum(s.startswith("rkl:SA") for s in rapid["inBoundaryOutsideRegionalInventory"]), 20)
        self.assertEqual(sum(s.startswith("rkl:BRT") for s in rapid["inBoundaryOutsideRegionalInventory"]), 7)
        komuter = self.data["coverage"]["hourly"]["inventory"]
        self.assertEqual(komuter, {"regionalCodes": 43, "codesWithoutOD": [], "inBoundaryOutsideRegionalInventory": []})

    def test_deduplication_directional_totals_and_exclusions(self):
        hourly, daily = (self.data["coverage"][k] for k in ("hourly", "daily"))
        self.assertEqual((hourly["sourceRows"], hourly["sourceTrips"]), (5615, 29088))
        self.assertEqual((hourly["matchedRows"], hourly["matchedTrips"]), (3105, 19036))
        self.assertEqual(hourly["excluded"], {"oneOutsideArea": {"rows": 2156, "trips": 9365},
                          "bothOutsideArea": {"rows": 315, "trips": 644}, "administrative": {"rows": 39, "trips": 43}})
        self.assertEqual(daily["verifiedPublisherSubtotals"], {"origin": 146, "destination": 114})
        self.assertEqual((daily["subtotalRowsRemoved"], daily["subtotalTripsRemoved"]), (260, 1363998))
        self.assertEqual((daily["matchedTrips"], daily["explicitZeroRows"]), (681999, 2156))
        self.assertEqual((daily["sameStationTrips"], hourly["sameStationTrips"]), (17274, 30))
        self.assertEqual(len(self.index), 189)
        self.assertEqual(self.stations[self.index["rkl:KG18A"]]["sourceLabels"], ["KG18: Bukit Bintang"])
        self.assertEqual(self.stations[self.index["rkl:MR6"]]["sourceLabels"], ["MR06: Bukit Bintang"])
        regional_ids = {f["properties"]["id"] for f in json.loads((ROOT / "public/data/stations.geojson").read_text())["features"]}
        self.assertTrue(set(self.index).issubset(regional_ids))
        for resolution, length, network in (("daily", 3, "rapid-rail"), ("hourly", 4, "komuter")):
            rows = self.data[resolution]
            self.assertEqual(len({tuple(r[:-1]) for r in rows}), len(rows))
            for row in rows:
                self.assertEqual(len(row), length)
                self.assertTrue(all(self.stations[i]["network"] == network for i in row[:2]))


class SourceAnomalies(unittest.TestCase):
    def test_duplicate_and_conflict(self):
        stations = {k: ("matched", {"id": k}) for k in ("a", "b")}
        row = {"origin": "a", "destination": "b", "ridership": 3}
        cells, coverage = build_pairs([row, row], "daily", stations)
        self.assertEqual(cells, {("a", "b"): 3})
        self.assertEqual(coverage["duplicateRowsRemoved"], 1)
        with self.assertRaisesRegex(ValueError, "Conflicting duplicate"):
            build_pairs([row, {**row, "ridership": 4}], "daily", stations)
        stations["alternate"] = stations["a"]
        with self.assertRaisesRegex(ValueError, "same OD cell"):
            build_pairs([row, {**row, "origin": "alternate"}], "daily", stations)
        with self.assertRaisesRegex(ValueError, "subtotal"):
            build_pairs([row, {**row, "origin": "A0: All Stations", "ridership": 5}], "daily", stations)

    def test_unmatched_and_ambiguous_withheld(self):
        self.assertEqual(gate_code("PYL07: Metro Prima"), "PY7")
        self.assertEqual(gate_code("KG018A"), "KG18A")
        dupes = {"KG18A": [("matched", {"id": "first"}), ("matched", {"id": "second"})]}
        self.assertEqual(resolve("KG18: Bukit Bintang", "rkl", dupes), ("ambiguous", None))
        self.assertEqual(resolve("unlisted station", "ktmb", {}), ("unmatched", None))
        self.assertEqual(resolve("Penalty", "ktmb", {}), ("administrative", None))


if __name__ == "__main__":
    unittest.main()
