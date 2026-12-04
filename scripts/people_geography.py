"""Reconcile WorldPop to authority controls and map OSM destinations on a 1 km UTM grid."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile

import numpy as np
import osmium
import rasterio
from pyproj import Transformer
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds, Window
from scipy.spatial import cKDTree
from shapely import STRtree, from_wkb
from shapely.geometry import box, shape, Point, mapping
from shapely.ops import transform

ROOT=Path(__file__).resolve().parents[1]
TO_GRID=Transformer.from_crs(4326,32647,always_xy=True).transform
TO_WGS=Transformer.from_crs(32647,4326,always_xy=True).transform
SCHOOL={"school","college","university","kindergarten","childcare","training"}
WORK={"office","commercial","industrial","warehouse","retail","factory","hospital","hotel","government","civic","university","college"}
SOCIAL={"clinic","hospital","community_centre","library","place_of_worship","marketplace","food_court","restaurant","cafe","cinema","theatre","social_centre","bus_station"}
WORK_LAND={"commercial","industrial","retail","port"}
CATEGORIES=("workFloor","workLand","workSites","schoolArea","schoolSites","otherArea","otherSites")
MIX={"work":{"workFloor":.45,"workLand":.25,"workSites":.20,"home":.10},
     "school":{"schoolArea":.50,"schoolSites":.35,"home":.15},
     "other":{"otherArea":.25,"otherSites":.45,"home":.30}}


def check_source(path,record):
    with path.open("rb") as source:
        digest=hashlib.file_digest(source,"sha256").hexdigest()
    if digest!=record["sha256"]:raise ValueError(f"Unmatched source digest for {path}")


def grid(geos):
    records=[];pieces=[];lookup={}
    for zone,geom in geos.items():
        g=transform(TO_GRID,geom)
        xmin,ymin,xmax,ymax=g.bounds
        for x in range(math.floor(xmin/1000),math.ceil(xmax/1000)):
            for y in range(math.floor(ymin/1000),math.ceil(ymax/1000)):
                cell=box(x*1000,y*1000,(x+1)*1000,(y+1)*1000)
                if not g.intersects(cell):continue
                clipped=cell.intersection(g)
                if clipped.area<1:continue
                point=clipped.centroid
                if not clipped.covers(point):point=clipped.representative_point()
                lon,lat=TO_WGS(point.x,point.y)
                bbox=transform(TO_WGS,cell).bounds
                lookup[zone,x,y]=len(records);pieces.append(clipped)
                records.append(dict(id=f"{zone}/{x}/{y}",zone=zone,x=x,y=y,lon=round(lon,6),lat=round(lat,6),
                                    bbox=[round(v,6) for v in bbox],areaKm2=round(clipped.area/1e6,5),rawHome=0.,**dict.fromkeys(CATEGORIES,0.)))
    return records,pieces,lookup


def residential(raster,zones,records,lookup):
    with rasterio.open(raster) as ds:
        if ds.crs.to_epsg()!=4326:raise ValueError("Expected a WGS84 WorldPop raster")
        for zone,geom in zones.items():
            raw=from_bounds(*geom.bounds,transform=ds.transform)
            col,row=math.floor(raw.col_off),math.floor(raw.row_off)
            win=Window(col,row,math.ceil(raw.col_off+raw.width)-col,math.ceil(raw.row_off+raw.height)-row)
            aff=ds.window_transform(win)
            pop=ds.read(1,window=win,masked=True).filled(0)
            mask=geometry_mask([mapping(geom)],pop.shape,aff,invert=True)
            yy,xx=np.where(mask & (pop>0))
            lon,lat=aff*(xx+.5,yy+.5)
            e,n=TO_GRID(lon,lat);ix=np.floor(e/1000).astype(int);iy=np.floor(n/1000).astype(int)
            keys=ix*10000+iy
            unique,inv=np.unique(keys,return_inverse=True)
            sums=np.bincount(inv,weights=pop[yy,xx])
            for key,count in zip(unique,sums):
                idx=lookup.get((zone,int(key//10000),int(key%10000)))
                if idx is not None:records[idx]["rawHome"]+=float(count)


def osm_weights(pbf,records,pieces):
    tree=STRtree(pieces);factory=osmium.geom.WKBFactory();places=defaultdict(list);counts=Counter()
    for item in osmium.FileProcessor(str(pbf)).with_locations().with_areas():
        if not (item.is_node() or item.is_area()):continue
        t=item.tags;amenity=t.get("amenity");building=t.get("building");land=t.get("landuse")
        shop=bool(t.get("shop"));office=bool(t.get("office") or t.get("craft"));leisure=t.get("leisure")
        study=amenity in SCHOOL or building in SCHOOL
        workplace=office or shop or building in WORK or amenity in {"hospital","clinic","townhall","bank"}
        other=shop or amenity in SOCIAL or bool(t.get("tourism")) or leisure in {"sports_centre","park","stadium","playground","fitness_centre"}
        place=t.get("place");named=place in {"neighbourhood","quarter","suburb","town","village","city"} and t.get("name")
        if item.is_node():
            if not (named or study or workplace or other) or not item.location.valid():continue
            x,y=TO_GRID(item.lon,item.lat);indices=tree.query(Point(x,y),predicate="intersects")
            if len(indices)==0:continue
            idx=int(indices[0]);r=records[idx]
            if named:places[r["zone"]].append((x,y,t.get("name:en") or t.get("name")))
            for k,hit in (("workSites",workplace),("schoolSites",study),("otherSites",other)):
                if hit:r[k]+=1;counts[k+"Nodes"]+=1
        else:
            if not (study or workplace or other or land in WORK_LAND):continue
            try:
                raw=from_wkb(bytes.fromhex(factory.create_multipolygon(item)))
                geom=transform(TO_GRID,raw)
                if not geom.is_valid:geom=geom.buffer(0)
            except (RuntimeError,ValueError):continue
            if geom.is_empty:continue
            indices=tree.query(geom,predicate="intersects")
            if len(indices)==0:continue
            try:levels=max(1,min(80,float(str(t.get("building:levels","1")).split(";")[0])))
            except ValueError:levels=1
            # Land cover and floor space are independent, normalized components.
            components={}
            if workplace and building:components["workFloor"]=levels
            if land in WORK_LAND:components["workLand"]=1
            if study:components["schoolArea"]=1
            if other or land=="retail":components["otherArea"]=1
            for k in components:counts[k+"Polygons"]+=1
            for idx in indices:
                area=geom.intersection(pieces[idx]).area
                for k,mult in components.items():records[idx][k]+=area*mult
            # An amenity mapped as a polygon is also a site. Count it once.
            point=geom.representative_point();ix=tree.query(point,predicate="intersects")
            if len(ix):
                for k,hit in (("workSites",workplace and (office or shop or amenity)),("schoolSites",amenity in SCHOOL),("otherSites",other)):
                    if hit:records[int(ix[0])][k]+=1;counts[k+"Areas"]+=1
    return places,dict(counts)


def allocate(records,zones,places):
    interests=[]
    for z in zones:
        rows=[r for r in records if r["zone"]==z["id"]]
        raw=sum(r["rawHome"] for r in rows)
        if not raw:raise ValueError(f"No raster residents in {z['id']}")
        for r in rows:r["home"]=math.floor(r["rawHome"]*z["population"]/raw)
        rest=z["population"]-sum(r["home"] for r in rows)
        for r in sorted(rows,key=lambda a:(-(a["rawHome"]*z["population"]/raw-a["home"]),a["id"]))[:rest]:r["home"]+=1
        totals={k:sum(r[k] for r in rows) for k in (*CATEGORIES,"home")}
        for role,mix in MIX.items():
            available={k:w for k,w in mix.items() if totals[k]>0}
            wsum=sum(available.values())
            for r in rows:r[role]=round(sum(w*r[k]/totals[k] for k,w in available.items())/wsum,10)
        locs=places.get(z["id"],[]);index=cKDTree([(a,b) for a,b,_ in locs]) if locs else None
        for r in rows:
            if index:
                dist,i=index.query(TO_GRID(r["lon"],r["lat"]))
                if dist<=2500:r["name"]=locs[i][2]
        interests.append({"id":z["id"],"rawRasterResidents":round(raw),"residents":z["population"],"jobs":z["jobs"],
                          "sourceTotals":{k:round(totals[k],1) for k in CATEGORIES},"namedPlaces":len(locs)})
    kept=[]
    for r in records:
        if not (r["home"] or r["work"] or r["school"] or r["other"]):continue
        for k in (*CATEGORIES,"rawHome"):r.pop(k,None)
        kept.append(r)
    return kept,interests


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache",type=Path,default=ROOT/".cache/raw/blobs")
    parser.add_argument("--worldpop",type=Path);parser.add_argument("--pbf",type=Path)
    parser.add_argument("--output",type=Path,default=ROOT/"public/data/people-geography.json")
    args=parser.parse_args();lock=json.loads((ROOT/"sources/inputs.lock.json").read_text())
    raster=args.worldpop or args.cache/lock["worldpop"]["sha256"];source=args.pbf or args.cache/lock["pbf"]["sha256"]
    check_source(raster,lock["worldpop"]);check_source(source,lock["pbf"])
    zones=json.loads((ROOT/"public/data/zones.json").read_text())
    geo=json.loads((ROOT/"public/data/authorities.geojson").read_text())
    polygons={f["properties"]["id"]:shape(f["geometry"]) for f in geo["features"]}
    records,pieces,lookup=grid(polygons)
    residential(raster,polygons,records,lookup)
    bounds=[p.bounds for p in polygons.values()]
    bbox=",".join(str(v) for v in (min(b[0] for b in bounds)-.02,min(b[1] for b in bounds)-.02,max(b[2] for b in bounds)+.02,max(b[3] for b in bounds)+.02))
    with tempfile.TemporaryDirectory() as work:
        stream=Path(work)/"source.osm.pbf";stream.symlink_to(source.resolve())
        subset=Path(work)/"regional.osm.pbf"
        subprocess.run(["osmium","extract","-b",bbox,str(stream),"-o",str(subset)],check=True)
        places,counters=osm_weights(subset,records,pieces)
    kept,audit=allocate(records,zones,places)
    payload={"version":1,"date":"2025-10-15","timeZone":"Asia/Kuala_Lumpur","grid":{"metres":1000,"crs":"EPSG:32647","displayCrs":"EPSG:4326"},
             "cells":kept,"zones":audit,"sourceCounts":counters,"opportunityMix":MIX,
             "sources":[{"name":"WorldPop 2025 R2025A v1 constrained population, 100 m","sha256":lock["worldpop"]["sha256"],"url":lock["worldpop"]["url"],"licence":"CC BY 4.0"},
                        {"name":"OpenStreetMap contributors via Geofabrik, 1 January 2025","sha256":lock["pbf"]["sha256"],"url":lock["pbf"]["url"],"licence":"ODbL 1.0"},
                        {"name":"DOSM district population 2025, authority crosswalk and employment proxies","url":lock["pop"]["url"],"licence":"CC BY 4.0"}]}
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(payload,ensure_ascii=False,separators=(",",":"))+"\n")
    print(f"{len(kept)} occupied or attraction cells; {sum(r['home'] for r in kept):,} home residents; {counters}")


if __name__=="__main__":main()
