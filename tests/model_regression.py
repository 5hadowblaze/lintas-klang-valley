"""Numerical, itinerary, intervention, native-product and import regression checks."""
import json
import math
import unittest
from collections import defaultdict
from model import default_scenario, journey, simulate
from model.config import PARAMS, ROOT
from model.geography import km

def edited(kind,zone="kajang",value=1,**kw):
    return {"edits":[{"type":kind,"zoneId":zone,"value":value,**kw}]}

class RegionalModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b=simulate()
    def test_region_and_conservation(self):
        r=self.b
        self.assertEqual(len(r["zones"]),11);self.assertEqual(r["validation"]["activeDestinations"],11)
        self.assertTrue(all(x["areaKm2"]>0 and x["intrazonalJourneys"]>0 and x["crossZonalDepartures"]>0 for x in r["audit"]))
        self.assertTrue(all(sum(1 for row in r["coverage"] if row["zone"]==z["id"])==33 for z in r["zones"]))
        self.assertAlmostEqual(sum(x["journeys"] for x in r["od"]),r["summary"]["personJourneys"],delta=.1)
        self.assertAlmostEqual(sum(v["personJourneys"] for v in r["periods"].values()),r["summary"]["personJourneys"],delta=.001)
        resident=sum(z["population"] for z in r["zones"])*PARAMS["tripsPerResident"]
        self.assertAlmostEqual(r["summary"]["personJourneys"]-resident,sum(i["journeys"] for i in r["externalOD"]),delta=.02)
        self.assertAlmostEqual(sum(x["journeys"] for x in r["modeTransitions"]),r["summary"]["personJourneys"],delta=.01)
        self.assertAlmostEqual(sum(x["share"] for x in r["modeShares"]),1,places=5)
    def test_directed_links_and_flows(self):
        r=self.b
        self.assertEqual(len(r["links"]),57)
        self.assertTrue(all(l["geometrySource"]=="OpenStreetMap directed road path" for l in r["links"]))
        for l in r["links"]:
            self.assertGreater(l["km"],0)
            for flow in l["periods"].values():
                self.assertAlmostEqual(flow["vehiclesPerHour"],sum(flow["byClass"].values()),delta=.0005)
        for o,d in (("klang","petaling-jaya"),("selayang","putrajaya"),("kuala-langat","kuala-lumpur")):
            v=journey(o,d,"car")
            self.assertTrue(v["feasible"]);self.assertGreater(len(v["legs"][0]["coordinates"]),4)
    def test_no_edit_and_timetable(self):
        self.assertEqual(simulate({"id":"repeat","edits":[]})["summary"],self.b["summary"])
        r=simulate(edited("feeder_frequency",value=2)); self.assertGreater(r["summary"]["transitBoardings"],self.b["summary"]["transitBoardings"])
        def departures(run,p):
            return next(row["departureMinutes"] for row in run["service"] if row["zone"]=="kajang" and row["period"]==p)
        for p in ("am","pm","offpeak"):
            a=departures(self.b,p);b=departures(r,p);self.assertAlmostEqual(a[1]-a[0],2*(b[1]-b[0]),places=4)
    def test_downstream_capacity_and_closed_road(self):
        r=simulate(edited("bus_lane"));base={x["id"]:x for x in self.b["links"]}
        self.assertTrue(any(x["periods"]["am"]["vehiclesPerHour"]!=base[x["id"]]["periods"]["am"]["vehiclesPerHour"] for x in r["links"] if "kajang" not in x["id"]))
        lid="klang--shah-alam";q=simulate(edited("close_road","klang",1,linkId=lid))
        l=next(x for x in q["links"] if x["id"]==lid);self.assertEqual(l["periods"]["am"]["vehiclesPerHour"],0)
        self.assertTrue(journey("klang","shah-alam","car",scenario=edited("close_road","klang",1,linkId=lid))["feasible"])
    def test_transfers_and_active_routes(self):
        v=journey("petaling-jaya","kuala-lumpur","transit")
        self.assertEqual([l["mode"] for l in v["legs"]],["walk","bus","rail","walk"])
        self.assertEqual((v["personJourneys"],v["boardings"]),(1,2))
        for a,b in zip(v["legs"],v["legs"][1:]):
            self.assertEqual(a["endMinute"],b["startMinute"])
            self.assertLess(km(a["coordinates"][-1],b["coordinates"][0]),.015)
        st=journey("petaling-jaya","kuala-lumpur","transit",step_free=True)
        for case in (v,st):
            egress=case["legs"][-1];rail=case["legs"][2]
            self.assertEqual(egress["destinationOsmNode"],11598035775)
            self.assertEqual(egress["coordinates"][-1],[101.6954105,3.1451617])
            self.assertGreater(len(rail["transferCoordinates"]),10)
            self.assertEqual(egress["accessEndpointOffsets"]["endMetres"],0)
        audit=json.loads((ROOT/"model/derived/pedestrian-water-audit.json").read_text())
        rows=[x for x in audit["routeChecks"] if x["od"]=="petaling-jaya--kuala-lumpur" and x["role"] in ("access","egress","transfer")]
        self.assertEqual(len(rows),6)
        for row in audit["routeChecks"]:
            if row["released"]:
                self.assertLessEqual(row["unexplainedWaterMetres"],.5)
                self.assertFalse(row["startInWater"] or row["endInWater"])
        unavailable=journey("subang-jaya","kajang","transit",step_free=True)
        self.assertFalse(unavailable["feasible"])
        self.assertEqual(unavailable["legs"],[])
        longer=journey("klang","kuala-lumpur","transit")
        self.assertTrue(longer["feasible"])
        self.assertEqual(longer["legs"][-1]["coordinates"][-1],[101.6954105,3.1451617])
        self.assertFalse(any(l["schematic"] for l in longer["legs"] if l["mode"] in ("walk","wheelchair")))
        self.assertTrue(all(x["waterMetres"]==0 and not x["endInWater"] for x in rows))
        self.assertEqual(v["id"],st["id"]);self.assertEqual(st["legs"][0]["mode"],"wheelchair");self.assertFalse(st["stepFreeVerified"])
        for m in ("walk","wheelchair","cycle"):
            a=journey("kajang","kajang",m);self.assertTrue(a["feasible"]);self.assertGreater(len(a["legs"][0]["coordinates"]),3)
        self.assertTrue(journey("petaling-jaya","kuala-lumpur","bike_transit")["feasible"])
        self.assertFalse(journey("kuala-langat","kuala-lumpur","micromobility")["feasible"])
    def test_shared_vehicle_roles_and_empty_taxi(self):
        driver=journey("klang","petaling-jaya","car");rider=journey("klang","petaling-jaya","car_passenger")
        self.assertNotEqual(driver["id"],rider["id"]);self.assertEqual(driver["vehicles"][0]["id"],rider["vehicles"][0]["id"])
        self.assertEqual(rider["legs"][0]["role"],"passenger");self.assertEqual(driver["vehicles"][0]["occupancy"],2)
        self.assertEqual(journey("kajang","kajang","pillion")["legs"][0]["role"],"pillion")
        tx=journey("petaling-jaya","kuala-lumpur","taxi",start_minute=1438)
        self.assertEqual([m["occupancy"] for m in tx["vehicles"]],[0,1,0]);self.assertEqual(tx["personJourneys"],1)
        self.assertGreater(tx["vehicles"][-1]["endMinute"],1440)
        approach,occupied,reposition=tx["vehicles"]
        self.assertLess(km(approach["coordinates"][-1],occupied["coordinates"][0]),.001)
        self.assertLess(km(reposition["coordinates"][0],occupied["coordinates"][-1]),.001)
        return_path=journey("kuala-lumpur","petaling-jaya","car")["legs"][0]["coordinates"]
        # Native OSM directional return geometry starts where the occupied ride ended.
        self.assertLess(km(reposition["coordinates"][1],return_path[1]),.001)
        self.assertAlmostEqual((approach["distanceKm"]+reposition["distanceKm"])/occupied["distanceKm"],.34,places=3)
        self.assertAlmostEqual(self.b["summary"]["emptyTaxiMovements"],self.b["summary"]["taxiPickups"]*2,places=3)
        v=journey("klang","shah-alam","freight");self.assertEqual(v["personJourneys"],0);self.assertGreater(v["vehicles"][0]["tonnes"],0)
        self.assertGreater(self.b["summary"]["freightTonneKm"],self.b["summary"]["freightTonnes"])
    def test_local_taxi_and_od_import(self):
        new={"taxiByZonePeriod":[{"zone":"petaling-jaya","period":"am","taxiWaitMinutes":2,"taxiEmptyRatio":.05}]}
        self.assertEqual(journey("petaling-jaya","kuala-lumpur","taxi",scenario=new)["legs"][0]["waitMinutes"],2)
        self.assertEqual(journey("klang","kuala-lumpur","taxi",scenario=new)["legs"][0]["waitMinutes"],7)
        self.assertEqual(journey("petaling-jaya","kuala-lumpur","taxi",period="pm",scenario=new)["legs"][0]["waitMinutes"],7)
        self.assertNotEqual(simulate(new)["summary"]["taxiEmptyKm"],self.b["summary"]["taxiEmptyKm"])
        row={"origin":"klang","destination":"petaling-jaya","period":"am","mode":"car","trips":127,"date":"2025-10-15","purpose":"work","units":"person_journeys","source":"test"}
        r=simulate({"odOverrides":[row]})
        self.assertEqual(next(i["journeys"] for i in r["od"] if all(i[k]==row[k] for k in ("origin","destination","mode","period"))),127)
        with self.assertRaises(ValueError):simulate({"odOverrides":[{**row,"units":"vehicles"}]})
    def test_growth_zero_capacity_controls(self):
        z=simulate({**edited("rezoning",value=0),"year":2035});base=simulate({"year":2035})
        self.assertEqual(z["summary"],base["summary"]);self.assertGreater(base["validation"]["population"],self.b["validation"]["population"])
        r=simulate({**edited("rezoning",value=.5),"year":2035})
        self.assertAlmostEqual(r["validation"]["population"],base["validation"]["population"],delta=.01)
        self.assertNotEqual(r["zones"][8]["population"],base["zones"][8]["population"])
        for c in ("baseline","transport","rezoning","both"):
            for a in ("low","central","high"):
                values=[x for x in r["growth"] if x["year"]==2035 and x["case"]==c and x["assumption"]==a]
                self.assertEqual(len(values),11);self.assertAlmostEqual(sum(x["population"] for x in values),base["validation"]["population"],delta=.02)
                self.assertTrue(all(x["occupiedDwellings"]<=x["dwellingCapacity"]+.01 for x in values))
        lo=simulate({"assumption":"low"});hi=simulate({"assumption":"high"})
        self.assertAlmostEqual(lo["summary"]["personJourneys"],hi["summary"]["personJourneys"],places=2)
        self.assertNotEqual(lo["summary"]["vehicleKm"],hi["summary"]["vehicleKm"])
    def test_dated_micromobility_permissions(self):
        route={"id":"imported-test-route","source":"synthetic local permission fixture","permission":"permitted",
            "origin":"subang-jaya","destination":"subang-jaya","effectiveFrom":"2025-10-01","effectiveTo":"2025-10-31",
            "links":[{"id":"fixtureA","coordinates":[[101.588,3.075],[101.589,3.075]]},{"id":"fixtureB","coordinates":[[101.589,3.075],[101.590,3.076]]}],
            "speedKph":12,"headwayMinutes":8,"accessMinutes":2,"unlockRM":1,"perMinuteRM":.2}
        s={"micromobilityRoutes":[route]}
        v=journey("subang-jaya","subang-jaya","micromobility",scenario=s)
        self.assertTrue(v["feasible"]);self.assertEqual(v["legs"][0]["waitMinutes"],4)
        self.assertEqual(v["legs"][0]["linkIds"],["fixtureA","fixtureB"]);self.assertEqual(v["vehicles"][0]["occupancy"],1)
        self.assertGreater(next(m["journeys"] for m in simulate(s)["modeShares"] if m["mode"]=="micromobility"),0)
        for replacement in ({**route,"effectiveTo":"2025-10-10"},{**route,"permission":"closed"}):
            self.assertFalse(journey("subang-jaya","subang-jaya","micromobility",scenario={"micromobilityRoutes":[replacement]})["feasible"])
        closed={**route,"id":"closure","permission":"closed","links":route["links"][:1]}
        self.assertFalse(journey("subang-jaya","subang-jaya","micromobility",scenario={"micromobilityRoutes":[route,closed]})["feasible"])
    def test_bounded_evidence_updates(self):
        from model.observations import apply_counts
        row={"use":"training","source":"controlled synthetic trial","date":"2025-10-15","period":"am","site":"A",
            "matched_origin":"kajang","matched_destination":"kajang","matched_mode":"walk","scope":"walk_only","link_id":"kajang--kajang",
            "direction":"kajang->kajang","capture_share":.02,"interval_minutes":180,"count":1200,"units":"pedestrians"}
        rail={"origin":"KJ20","destination":"KJ14","use":"training","period":"daily","date":"2025-10-15","count":3000,"units":"gate_trips","source":"test"}
        doc,audit=apply_counts(default_scenario(),[{"kind":"walking_count","rows":[row,{**row,"scope":"all pedestrians"},{**row,"use":"holdout"}]},
            {"kind":"transit_gate","rows":[rail,{**rail,"origin":"not-in-feed"}]}])
        self.assertEqual([r["updated"] for r in audit],[True,False,False,True,False])
        self.assertTrue(all(2/3<=i["factor"]<=1.5 for i in doc["odModeFactors"]))
        q=simulate(doc);self.assertAlmostEqual(q["summary"]["personJourneys"],self.b["summary"]["personJourneys"],3)
        def cell(q):return next(v["journeys"] for v in q["od"] if v["mode"]=="walk" and v["period"]=="am" and v["origin"]==v["destination"]=="kajang")
        self.assertNotEqual(cell(q),cell(self.b))
    def test_silo_control_handoff(self):
        from model.landuse import scenario_from_silo
        source={"runId":"SILO-unit","engine":"SILO test fixture","scenario":default_scenario(),"growth":[
            {"zone":z["id"],"year":2035,"case":"both","assumption":"central","population":z["population"]*1.1,
             "households":z["population"]/3.5,"jobs":z["jobs"]*1.05} for z in self.b["zones"]]}
        doc=scenario_from_silo(source,2035);q=simulate(doc)
        self.assertEqual(q["zones"][0]["landUseRunId"],"SILO-unit")
        self.assertAlmostEqual(q["validation"]["population"],self.b["validation"]["population"]*1.1,3)
        self.assertAlmostEqual(q["validation"]["jobs"],self.b["validation"]["jobs"]*1.05,3)
        doc["landUseControls"]["zones"].pop()
        with self.assertRaises(ValueError):simulate(doc)
    def test_native_results(self):
        for spec in ({},json.loads((ROOT/"scenarios/kajang-feeder.json").read_text())):
            r=simulate(spec);q=r["engineProducts"]["matsim"]
            self.assertEqual(q["runId"],r["runId"]);self.assertEqual(q["inputPlans"],q["arrivals"]);self.assertEqual(q["stuck"],0)
            valid={e["id"] for e in r["links"]}
            self.assertTrue(all(seg["linkId"] in valid and seg["endMinute"]>=seg["startMinute"] for x in q["vehicleSegments"] for seg in x["segments"]))
        self.assertEqual(len(self.b["engineProducts"]["r5"]["od"]),605)
        self.assertFalse(simulate(edited("parking",value=2))["engineProducts"])
if __name__=="__main__":unittest.main()
