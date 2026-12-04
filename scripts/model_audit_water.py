"""Intersect representative pedestrian geometry with mapped surface water and bridge/tunnel ways."""
import argparse, json, sys
from pathlib import Path
import osmium
from shapely import STRtree, wkb
from shapely.geometry import LineString, Point
from shapely.ops import unary_union
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from model.geography import km


def audit(active, water_source, network_source):
    f=osmium.geom.WKBFactory()
    waters=[]
    for area in osmium.FileProcessor(str(water_source)).with_locations().with_areas():
        if not area.is_area() or not (area.tags.get("natural")=="water" or area.tags.get("waterway")=="riverbank"):continue
        try:
            g=wkb.loads(f.create_multipolygon(area),hex=True)
            if g.is_valid:waters.append(g)
        except RuntimeError:continue
    water=STRtree(waters)
    bridges=[]
    for way in osmium.FileProcessor(str(network_source)).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)):
        if way.tags.get("bridge") in (None,"no") and way.tags.get("tunnel") in (None,"no"):continue
        try:bridges.append(wkb.loads(f.create_linestring(way),hex=True).buffer(.000045))
        except RuntimeError:continue
    bridge=STRtree(bridges)
    records=[]
    for key,row in active.items():
        profiles=("access","transfer","egress","stationExit","parkTransfer","bikeTransfer")
        paths=[(role,profile,coords) for role in profiles for profile,coords in row.get(role,{}).items()]
        for role,profile in (("zoneFeeder","motor"),("zoneEgress","motor"),("bikeAccess","cycle"),("parkAccess","motor"),
                             ("coordinates","walk"),("wheelchairCoordinates","wheelchair"),("cycleCoordinates","cycle")):
            if row.get(role):paths.append((role,profile,row[role]))
        for role,profile,coords in paths:
            if len(coords)<2:continue
            route=LineString(coords)
            candidates=water.query(route,predicate="intersects")
            wet=route.intersection(unary_union([waters[i] for i in candidates]))
            grade=bridge.query(wet,predicate="intersects")
            overlap=wet.difference(unary_union([bridges[i] for i in grade]))
            start,end=Point(coords[0]),Point(coords[-1])
            distance=water.nearest(end)
            records.append(dict(od=key,role=role,profile=profile,vertices=len(coords),
                            waterMetres=round(wet.length*111000,2),unexplainedWaterMetres=round(overlap.length*111000,2),
                            startInWater=bool(len(water.query(start,predicate="intersects"))),
                            endInWater=bool(len(water.query(end,predicate="intersects"))),
                            endWaterClearanceMetres=round(waters[distance].distance(end)*111000,1)))
    return dict(waterPolygons=len(waters),gradeSeparatedWays=len(bridges),routeChecks=records)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("water",type=Path);p.add_argument("network",type=Path)
    p.add_argument("--active",type=Path,default=Path("model/derived/active.json"));p.add_argument("--output",type=Path,required=True)
    p.add_argument("--screened-output",type=Path,help="Write connected routes with unsupported water crossings removed")
    args=p.parse_args();active=json.loads(args.active.read_text());result=audit(active,args.water,args.network)
    for row in result["routeChecks"]:
        rejected=row["unexplainedWaterMetres"]>.5 or row["endInWater"] or row["startInWater"]
        row["released"]=not rejected
        if rejected:
            entry=active[row["od"]];role=row["role"]
            if isinstance(entry.get(role),dict):entry[role].pop(row["profile"],None)
            else:entry.pop(role,None)
    if args.screened_output:args.screened_output.write_text(json.dumps(active,separators=(",",":")))
    args.output.write_text(json.dumps(result,separators=(",",":")))
