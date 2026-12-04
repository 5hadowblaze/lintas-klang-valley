import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from collections import Counter

from sources.imports import normalize_import
from sources.realtime import latest_positions

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"public/data"
def read(name):return json.loads((DATA/name).read_text())

class DataContracts(unittest.TestCase):
    def test_crosswalk(self):
        zones=read("zones.json");districts=read("districts.geojson")["features"];cross=read("crosswalk.json")
        self.assertEqual(len(zones),11);self.assertEqual(sum(z['core'] for z in zones),10)
        by_zone=Counter();by_district=Counter()
        for row in cross:
            by_zone[row["authority"]]+=row["residents"];by_district[row["district"]]+=row["residents"]
        self.assertEqual(by_zone,{z['name']:z['population'] for z in zones})
        self.assertEqual(by_district,{f["properties"]["name"]:f["properties"]["population"] for f in districts})
        self.assertEqual(sum(by_zone.values()),8932700)

    def test_service_calendar_and_stops(self):
        stops={f["properties"]["id"] for f in read("stations.geojson")["features"]}
        departures=read("departures.json");patterns=read("service-patterns.json")
        self.assertTrue(set(departures)<=stops)
        for p in patterns.values():
            self.assertEqual(len(p["departures"]),len(p["stopIds"]));self.assertEqual(len(p["arrivals"]),len(p["stopIds"]))
            self.assertEqual(p["serviceDate"],"2026-12-09")
        self.assertFalse(any(p["routeId"] in {"rkl:SA","rkl:BRT"} for p in patterns.values()))

    def test_lock_archives(self):
        lock=json.loads((ROOT/"sources/inputs.lock.json").read_text())
        for k,v in lock.items():
            if "bundled" in v:
                payload=(ROOT/"sources/snapshots"/v["bundled"]).read_bytes()
                self.assertEqual(hashlib.sha256(payload).hexdigest(),v["sha256"],k);self.assertEqual(len(payload),v["bytes"],k)

    def test_import_units(self):
        folder=ROOT/"sources/templates"
        for f in folder.glob("*.csv"):
            doc=normalize_import(f.stem,f.read_bytes(),f.name)
            self.assertEqual(doc["metadata"]["rowCount"],1)
        invalid=(folder/"od.csv").read_bytes().replace(b"person_journeys",b"vehicles")
        with self.assertRaisesRegex(ValueError,r"Row 2: units"):
            normalize_import("od",invalid)

    def test_observation_coverage(self):
        self.assertEqual(read("observations.json")["rapidod"]["trips"],681999)
        self.assertTrue(all(r["lon"] is None for r in read("road-counts.json")))
        history=read("observed-20251015.json")
        self.assertTrue(all(history["start"]<=v["timestamp"]<history["endExclusive"] for v in history["observations"]))
        with tempfile.TemporaryDirectory() as cache:
            off=latest_positions("bus",cache_directory=cache)
            self.assertEqual(off["status"],"archived");self.assertTrue(off["observations"])
            self.assertTrue(all(r["positionStatus"]=="archived" for r in off["observations"]))

if __name__=="__main__":unittest.main()
