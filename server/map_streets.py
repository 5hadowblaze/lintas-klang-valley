"""Directed street snapping for drawn feeder proposals, independent of demand."""
from bisect import bisect_left, bisect_right
from functools import lru_cache
import heapq
import math
from pathlib import Path
from time import monotonic
import numpy as np

class StreetGraph:
    def __init__(self,path):
        with np.load(path,allow_pickle=False) as f:
            xy=f['coords']
            self.x=memoryview(np.ascontiguousarray(xy[:,0]))
            self.y=memoryview(np.ascontiguousarray(xy[:,1]))
            self.offsets=memoryview(f['offsets']);self.targets=memoryview(f['targets'])
            self.keys=memoryview(f['cellKeys']);self.nodes=memoryview(f['cellNodes']);self.ids=memoryview(f['osmIds'])

    def snap(self,point):
        x,y=(round(v*1e6) for v in point);cx,cy=x//2000,y//2000
        nearest=None;best=120.0
        for col in range(cx-1,cx+2):
            for row in range(cy-1,cy+2):
                key=col*100000+row
                for j in range(bisect_left(self.keys,key),bisect_right(self.keys,key)):
                    n=self.nodes[j]
                    if self.offsets[n]==self.offsets[n+1]:continue
                    d=math.hypot((x-self.x[n])*.11104,(y-self.y[n])*.111195)
                    if d<best:nearest,best=n,d
        if nearest is None:
            raise ValueError("No eligible street vertex within 120 m of a waypoint. Move it closer to a mapped public street.")
        return nearest,best

    def route(self,start,end,deadline):
        if start==end:return [start]
        x,y=self.x,self.y
        ex,ey=x[end],y[end]
        queue=[(0.,0.,start)];dist={start:0.};prev={}
        while queue:
            _,cost,i=heapq.heappop(queue)
            if cost>dist.get(i,float('inf')):continue
            if i==end:
                nodes=[i]
                while i!=start:i=prev[i];nodes.append(i)
                return nodes[::-1]
            if len(prev)>240000 or monotonic()>deadline:
                raise ValueError("Street search exceeded its local routing limit. Add an intermediate waypoint.")
            xi,yi=x[i],y[i]
            for pos in range(self.offsets[i],self.offsets[i+1]):
                j=self.targets[pos]
                nx,ny=x[j],y[j]
                step=math.hypot((xi-nx)*.11104,(yi-ny)*.111195)
                total=cost+step
                if total<dist.get(j,float('inf')):
                    dist[j]=total;prev[j]=i
                    h=math.hypot((ex-nx)*.11104,(ey-ny)*.111195)
                    heapq.heappush(queue,(total+h,total,j))
        raise ValueError("These waypoints have no directed street path. Try a different carriageway or access point.")

    def via(self,points):
        if not 2<=len(points)<=32:
            raise ValueError("Draw between 2 and 32 street waypoints.")
        if any(len(p)!=2 or not all(math.isfinite(v) for v in p) for p in points):
            raise ValueError("Waypoints need finite longitude and latitude.")
        matched=[self.snap(p) for p in points];deadline=monotonic()+12
        path=[matched[0][0]]
        for (a,_),(b,_) in zip(matched,matched[1:]):
            path.extend(self.route(a,b,deadline)[1:])
        if len(path)<2:raise ValueError("Waypoints resolve to the same street vertex.")
        return {"type":"LineString","coordinates":[[self.x[i]/1e6,self.y[i]/1e6] for i in path],
                "routingSource":"OSM 2025-01-01 directed bus-permitted street graph",
                "waypoints":points,"snapDistancesMetres":[round(d,1) for _,d in matched],
                "snapNodeIds":[self.ids[n] for n,_ in matched],
                "routingLimits":"Static tagged access and direction. Turn relations, conditional access, vehicle clearance and kerb permissions are unverified."}

@lru_cache(maxsize=1)
def public_graph():
    return StreetGraph(Path(__file__).resolve().parents[1]/"public/city/feeder-streets.npz")
