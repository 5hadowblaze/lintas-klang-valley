// Derive a permanently resident coarse context from the same local OSM tiles
// so district flights retain coast, water and principal roads between levels.
import fs from 'node:fs/promises';
import {PMTiles} from 'pmtiles';
import {VectorTile} from '@mapbox/vector-tile';
import Pbf from 'pbf';
const bytes=await fs.readFile('public/city/klang-valley.pmtiles');
const pm=new PMTiles({getKey:()=> 'local-basemap',getBytes:async(offset,length)=>({data:bytes.buffer.slice(bytes.byteOffset+offset,bytes.byteOffset+offset+length)})});
const z=9,n=2**z,tx=x=>Math.floor((x+180)/360*n),ty=y=>Math.floor((1-Math.asinh(Math.tan(y*Math.PI/180))/Math.PI)/2*n);
function simplified(points,tolerance=.00060){
  if(points.length<3)return points;
  const keep=new Set([0,points.length-1]),stack=[[0,points.length-1]];
  while(stack.length){
    const [i,k]=stack.pop(),a=points[i],b=points[k],dx=b[0]-a[0],dy=b[1]-a[1];
    let at=-1,best=tolerance*tolerance;
    for(let j=i+1;j<k;j++){
      const px=points[j][0]-a[0],py=points[j][1]-a[1],t=Math.max(0,Math.min(1,(px*dx+py*dy)/(dx*dx+dy*dy||1)));
      const d=(px-t*dx)**2+(py-t*dy)**2;if(d>best){best=d;at=j;}
    }
    if(at>=0){keep.add(at);stack.push([i,at],[at,k]);}
  }
  return [...keep].sort((a,b)=>a-b).map(i=>points[i]);
}
function ringSet(rings){
  const outer=simplified(rings[0]);
  return outer.length<4?[]:[outer,...rings.slice(1).map(r=>simplified(r)).filter(r=>r.length>=4)];
}
function coarse(g){
  if(g.type==='LineString')g.coordinates=simplified(g.coordinates);
  else if(g.type==='MultiLineString')g.coordinates=g.coordinates.map(r=>simplified(r));
  else if(g.type==='Polygon')g.coordinates=ringSet(g.coordinates);
  else if(g.type==='MultiPolygon')g.coordinates=g.coordinates.map(ringSet).filter(r=>r.length);
  return g.coordinates.length?g:null;
}
const features=[];
for(let x=tx(100.95);x<=tx(102.1);x++)for(let y=ty(3.65);y<=ty(2.43);y++){
  const tile=await pm.getZxy(z,x,y);if(!tile)continue;
  const layers=new VectorTile(new Pbf(new Uint8Array(tile.data))).layers;
  for(const kind of ['earth','water','landcover','roads']){
    const layer=layers[kind];if(!layer)continue;
    for(let i=0;i<layer.length;i++){
      const f=layer.feature(i),detail=f.properties.kind;
      if(kind==='roads'&&!['highway','major_road'].includes(detail))continue;
      if(kind==='landcover'&&!['forest','wood','scrub','farmland'].includes(detail))continue;
      const geometry=coarse(f.toGeoJSON(x,y,z).geometry);if(!geometry)continue;
      if(geometry.type==='Point'||geometry.type==='MultiPoint')continue;
      features.push({type:'Feature',properties:{kind,detail},geometry});
    }
  }
}
await fs.writeFile('public/city/regional-context.geojson',JSON.stringify({type:'FeatureCollection',features},(k,v)=>typeof v==='number'?Number(v.toFixed(5)):v));
console.log(features.length+' features');
