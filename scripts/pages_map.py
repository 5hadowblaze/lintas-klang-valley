"""Prepare a static map, immutable PMTiles parts and a tile-on-demand OSM street graph.

Run after Vite builds the site: python3 scripts/pages_map.py dist.
Only Python's standard library is required.
"""
from array import array
from ast import literal_eval
from collections import defaultdict
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import struct
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'public/city'
ARCHIVES=('klang-valley','relief','buildings','access')
CHUNK=256*1024
CELL=20_000  # microdegrees, about 2.2 km in the study region
STATIC=('manifest.json','buildings.json','infrastructure.json','regional-context.geojson','structures.geojson',
        'komuter.json','airport-rail.geojson','fleet.glb','landmarks.glb','fonts')

def write_json(path,value):
    path.write_text(json.dumps(value,separators=(',',':')),encoding='utf-8')

def npy(archive,name,typecode):
    with archive.open(name+'.npy') as f:
        if f.read(6)!=b'\x93NUMPY':raise ValueError('Not a NumPy array')
        major,_=f.read(2);size=int.from_bytes(f.read(2 if major==1 else 4),'little')
        meta=literal_eval(f.read(size).decode('latin1'))
        if meta['fortran_order'] or meta['descr'] not in {'<i4','<u4','<i8'}:raise ValueError(meta)
        a=array(typecode);a.frombytes(f.read())
        if sys.byteorder!='little':a.byteswap()
        return a

def graph(source,out):
    with zipfile.ZipFile(source) as archive:
        xy=npy(archive,'coords','i'); offsets=npy(archive,'offsets','I')
        targets=npy(archive,'targets','I');osm=npy(archive,'osmIds','q')
    minx=min(xy[::2])//CELL;maxx=max(xy[::2])//CELL;miny=min(xy[1::2])//CELL;maxy=max(xy[1::2])//CELL
    cols=maxx-minx+1;rows=maxy-miny+1;tiles=defaultdict(list)
    for i in range(len(osm)):
        t=(xy[2*i]//CELL-minx)+cols*(xy[2*i+1]//CELL-miny);tiles[t].append(i)
    local_base=1<<max(16,max(map(len,tiles.values())).bit_length())
    if cols*rows*local_base>=2**32:raise ValueError('OSM tile addressing exceeds uint32')
    addresses=array('I',[0])*len(osm)
    for t,nodes in tiles.items():
        for j,i in enumerate(nodes):addresses[i]=t*local_base+j
    digest=hashlib.sha256(source.read_bytes()).hexdigest()[:12];directory='streets-'+digest
    folder=out/directory;folder.mkdir(exist_ok=True)
    for t,nodes in tiles.items():
        coords=array('i');identifiers=array('I');edges=array('I');index=array('I',[0])
        for i in nodes:
            coords.extend((xy[i*2],xy[i*2+1]))
            identifiers.extend((osm[i]&0xffffffff,osm[i]>>32))
            edges.extend(addresses[j] for j in targets[offsets[i]:offsets[i+1]]);index.append(len(edges))
        blocks=[coords,identifiers,index,edges]
        if sys.byteorder!='little':
            for block in blocks:block.byteswap()
        raw=struct.pack('<4I',0x3153564b,len(nodes),len(edges),t)+b''.join(b.tobytes() for b in blocks)
        (folder/(str(t)+'.bin.gz')).write_bytes(gzip.compress(raw,compresslevel=5,mtime=0))
    return dict(version=1,cell=CELL,minX=minx,minY=miny,columns=cols,rows=rows,localBase=local_base,
                directory=directory,tiles=sorted(tiles),nodes=len(osm),edges=len(targets))

def build(dest):
    city=dest.resolve()/'city'
    if city==SOURCE.resolve() or SOURCE.resolve() in city.parents:raise ValueError('Choose a separate site output directory')
    city.mkdir(parents=True,exist_ok=True)
    for item in STATIC:
        src=SOURCE/item
        if src.is_dir():shutil.copytree(src,city/item,dirs_exist_ok=True)
        else:shutil.copyfile(src,city/item)
    index={}
    for name in ARCHIVES:
        source=SOURCE/(name+'.pmtiles');digest=hashlib.sha256(source.read_bytes()).hexdigest()[:12]
        directory='archives/'+name+'-'+digest;folder=city/directory;folder.mkdir(parents=True,exist_ok=True)
        with source.open('rb') as f:
            n=0
            while part:=f.read(CHUNK):
                (folder/(str(n)+'.part')).write_bytes(part);n+=1
        index[name]=dict(bytes=source.stat().st_size,size=CHUNK,directory=directory,chunks=n)
    write_json(city/'pages-archives.json',dict(version=1,archives=index))
    streets=graph(SOURCE/'feeder-streets.npz',city);write_json(city/'pages-streets.json',streets)
    # Vite copies public/ wholesale for the local build. The static site reads
    # the replacement chunks only; keep the scientific source copies intact.
    for name in [n+'.pmtiles' for n in ARCHIVES]+['feeder-streets.npz','terrain-source-index.pmtiles']:
        (city/name).unlink(missing_ok=True)
    print(f'{sum(a["chunks"] for a in index.values())} archive parts, {len(streets["tiles"])} street tiles, {streets["nodes"]:,} vertices')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path);build(p.parse_args().output)
