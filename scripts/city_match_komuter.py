"""Match regional Komuter stop sequences to the dated OSM mainline railway.

This recovers alignment candidates where publisher shapes are absent. The
chosen parallel track and operating platform are not independently verified.
"""
import argparse
from collections import Counter,defaultdict
from functools import lru_cache
import heapq
import json
import math
from pathlib import Path
import osmium
from shapely import LineString, Point, STRtree

def build(data,out):
    stops={f['properties']['id']:f for f in json.loads((data/'stations.geojson').read_text())['features']}
    routes=json.loads((data/'routes.geojson').read_text())['features']
    patterns=json.loads((data/'service-patterns.json').read_text())
    coords={};adj=defaultdict(dict)
    for w in (osmium.FileProcessor(str(data/'network-20250101.osm.pbf')).with_locations()
              .with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.KeyFilter('railway'))):
        tags=w.tags
        if tags.get('railway')!='rail' or tags.get('service') in {'yard','siding','spur'}:continue
        if tags.get('gauge')=='1435' or tags.get('usage')=='tourism':continue
        prev=None
        for n in w.nodes:
            if not n.location.valid():prev=None;continue
            coords[n.ref]=[round(n.lon,6),round(n.lat,6)]
            if prev is not None and prev!=n.ref:
                d=math.dist(coords[prev],coords[n.ref])*111050
                adj[prev][n.ref]=d;adj[n.ref][prev]=d
            prev=n.ref
    # Snap only to a connected component of a regional scale.
    remaining=set(adj);components=[]
    while remaining:
        begin=remaining.pop();stack=[begin];seen={begin}
        while stack:
            cur=stack.pop()
            for nxt in adj[cur]:
                if nxt in remaining:seen.add(nxt);remaining.remove(nxt);stack.append(nxt)
        if len(seen)>150:components.append(seen)
    eligible=set().union(*components)
    edges=sorted((a,b) for a in eligible for b in adj[a] if a<b)
    lines=[LineString([coords[a],coords[b]]) for a,b in edges]
    tree=STRtree(lines);snap={};error={};cuts=defaultdict(list)
    # Split the nearest eligible track at its perpendicular foot. A station
    # need not sit near any original OSM vertex on a long straight section.
    for k,f in stops.items():
        if not k.startswith('ktmb:'):continue
        pt=Point(f['geometry']['coordinates']);idx=int(tree.nearest(pt));seg=lines[idx]
        m=seg.distance(pt)*111050
        if m>180:continue
        a,b=edges[idx];along=seg.project(pt,normalized=True);at=seg.interpolate(along,normalized=True)
        if along<1e-8:anchor=a
        elif along>1-1e-8:anchor=b
        else:
            anchor=-len(snap)-1
            coords[anchor]=[round(at.x,7),round(at.y,7)];cuts[a,b].append((along,anchor))
        snap[k]=anchor;error[k]=round(m,1)
    for (a,b),points in cuts.items():
        del adj[a][b],adj[b][a]
        seq=[a]+[k for _,k in sorted(points)]+[b]
        for u,v in zip(seq,seq[1:]):
            d=math.dist(coords[u],coords[v])*111050
            adj[u][v]=d;adj[v][u]=d
    @lru_cache(maxsize=None)
    def shortest(o,d):
        if o not in snap or d not in snap:return None
        start,end=snap[o],snap[d];dist={start:0.};prev={};q=[(0.,start)]
        while q:
            cost,u=heapq.heappop(q)
            if cost!=dist[u]:continue
            if u==end:break
            for v,w in adj[u].items():
                t=cost+w
                if t<dist.get(v,float('inf')):dist[v]=t;prev[v]=u;heapq.heappush(q,(t,v))
        if end not in prev:return None
        if dist[end]>math.dist(coords[start],coords[end])*111050*2.8+700:return None
        seq=[end]
        while seq[-1]!=start:seq.append(prev[seq[-1]])
        return [coords[n] for n in reversed(seq)]
    sections={};result=[];audit=Counter()
    for f in routes:
        meta=f['properties'];rid=meta['id']
        if meta['feed']!='ktmb' or meta.get('name') not in {'Port Klang Line','Seremban Line'}:continue
        original=patterns.get(rid)
        if not original:continue
        ids=original['stopIds'];first=None;parts=[]
        def save(end):
            if parts:
                result.append({'id':rid+'@'+str(first)+'-'+str(end),'original':rid,'first':first,'last':end,'sections':parts.copy()})
        for i,(a,b) in enumerate(zip(ids,ids[1:])):
            path=shortest(a,b)
            if not path:
                audit['unmatched_or_external_pairs_across_patterns']+=1
                if parts:save(i);parts=[];first=None
                continue
            if first is None:first=i
            key=a+'|'+b
            if key not in sections:sections[key]=path
            parts.append(key)
        if parts:save(len(ids)-1)
    export={'date':'2025-01-01','source':'OpenStreetMap via Geofabrik and KTMB GTFS weekday proxy',
        'licence':'OSM ODbL 1.0, GTFS CC BY 4.0','method':'Perpendicular stop snaps ≤180 m; shortest connected metre-gauge-compatible rail paths. Off-area/unmatched pairs split the pattern. Platform and specific parallel track unverified.',
        'audited':dict(audit),'snapMetres':error,'sections':sections,'patterns':result}
    out.write_text(json.dumps(export,separators=(',',':')))
    print(len(result),'matched spans',len(sections),'directional station pairs','max station snap',max(error.values()),'m',dict(audit))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--data',type=Path,default=Path('public/data'));p.add_argument('--out',type=Path,default=Path('public/city/komuter.json'));args=p.parse_args();build(args.data,args.out)
