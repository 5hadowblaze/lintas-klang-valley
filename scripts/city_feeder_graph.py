"""Create a compact directed OSM street graph for drawing new feeder alignments."""
from array import array
from pathlib import Path
import argparse
import numpy as np
import osmium

def build(source,target):
    permitted={"motorway","motorway_link","trunk","trunk_link","primary","primary_link","secondary","secondary_link",
               "tertiary","tertiary_link","unclassified","residential","service","living_street","busway","bus_guideway"}
    ids={}; x=array("i");y=array("i"); osm_ids=array("q")
    starts=array("I");ends=array("I")
    stream=osmium.FileProcessor(str(source)).with_locations().with_filter(osmium.filter.EntityFilter(osmium.osm.WAY))
    for way in stream:
        t=way.tags;h=t.get("highway")
        if h not in permitted:continue
        bus=t.get("bus") or t.get("psv")
        access=bus or t.get("motor_vehicle") or t.get("vehicle") or t.get("access")
        if access in {"no","private","permit","delivery","agricultural","forestry"}:continue
        if h=="service" and t.get("service") in {"driveway","parking_aisle","drive-through","alley"} and bus not in {"yes","designated"}:continue
        one=t.get("oneway:bus") or t.get("oneway:psv") or t.get("oneway") or ("yes" if h=="motorway" or t.get("junction")=="roundabout" else "no")
        prev=None
        for node in way.nodes:
            if not node.location.valid():prev=None;continue
            ref=node.ref
            if ref not in ids:
                ids[ref]=len(x);x.append(round(node.lon*1e6));y.append(round(node.lat*1e6));osm_ids.append(ref)
            index=ids[ref]
            if prev is not None and prev!=index:
                if one not in {"-1","reverse"}:starts.append(prev);ends.append(index)
                if one not in {"yes","1","true"}:starts.append(index);ends.append(prev)
            prev=index
    coords=np.column_stack([np.array(x,dtype="<i4"),np.array(y,dtype="<i4")])
    a=np.array(starts,dtype="<u4"); b=np.array(ends,dtype="<u4"); order=np.argsort(a,kind="stable")
    offsets=np.zeros(len(coords)+1,dtype="<u4");offsets[1:]=np.cumsum(np.bincount(a,minlength=len(coords)),dtype="<u4")
    # Cell keys are ordered for binary search without materialising a spatial tree.
    cells=(coords[:,0].astype('int64')//2000)*100000+(coords[:,1].astype('int64')//2000)
    sorted_cells=np.argsort(cells,kind='stable')
    np.savez_compressed(target,coords=coords,offsets=offsets,targets=b[order],
                        cellKeys=cells[sorted_cells],cellNodes=sorted_cells.astype("<u4"),osmIds=np.array(osm_ids,dtype="<i8"))
    print(len(coords),"vertices",len(a),"directed edges",target.stat().st_size,"archive bytes")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pbf",type=Path,default=Path("public/data/network-20250101.osm.pbf"))
    p.add_argument("--output",type=Path,default=Path("public/city/feeder-streets.npz"))
    args=p.parse_args();build(args.pbf,args.output)
