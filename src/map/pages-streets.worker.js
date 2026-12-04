import {sitePath} from '../paths.js';
import {gunzipSync} from 'fflate';

let inventory;
const tiles=new Map();
function manifest(){
  inventory??=fetch(sitePath('/city/pages-streets.json')).then(async r=>{
    if(!r.ok)throw Error('Street routing inventory unavailable.');
    const m=await r.json();return {...m,available:new Set(m.tiles)};
  }).catch(err=>{inventory=null;throw err;});
  return inventory;
}
async function loadTile(m,t){
  const data=await fetch(sitePath('/city/'+m.directory+'/'+t+'.bin.gz'));
  if(!data.ok)throw Error('A street tile could not be loaded. Retry the drawing.');
  let buffer=await data.arrayBuffer();
  const magic=new Uint8Array(buffer,0,2);
  if(magic[0]===0x1f&&magic[1]===0x8b){
    if(typeof DecompressionStream==='function'){
      const stream=new Blob([buffer]).stream().pipeThrough(new DecompressionStream('gzip'));
      buffer=await new Response(stream).arrayBuffer();
    }else buffer=gunzipSync(new Uint8Array(buffer)).buffer;
  }
  const a=new Uint32Array(buffer),n=a[1],e=a[2];
  if(a[0]!==0x3153564b||a[3]!==t||a.length!==5+5*n+e)throw Error('Invalid street routing tile.');
  const xy=new Int32Array(buffer,16,2*n),ids=a.subarray(4+2*n,4+4*n);
  const offsets=a.subarray(4+4*n,5+5*n),neighbors=a.subarray(5+5*n);
  return {n,xy,ids,offsets,neighbors};
}
function tile(m,id){
  let entry=tiles.get(id);
  if(entry){tiles.delete(id);tiles.set(id,entry);return entry;}
  entry=loadTile(m,id).then(result=>{if(tiles.get(id)===entry)tiles.set(id,result);return result;}).catch(e=>{
    if(tiles.get(id)===entry)tiles.delete(id);throw e;
  });
  tiles.set(id,entry);
  if(tiles.size>96)tiles.delete(tiles.keys().next().value);
  return entry;
}
const distance=(x,y,u,v)=>Math.hypot((x-u)*.11104,(y-v)*.111195);
async function snap(m,point){
  const x=Math.round(point[0]*1e6),y=Math.round(point[1]*1e6);
  const idList=[];
  for(let row=Math.floor((y-1081)/m.cell)-m.minY;row<=Math.floor((y+1081)/m.cell)-m.minY;row++){
    for(let col=Math.floor((x-1081)/m.cell)-m.minX;col<=Math.floor((x+1081)/m.cell)-m.minX;col++){
      if(row<0||row>=m.rows||col<0||col>=m.columns)continue;
      const t=row*m.columns+col;if(m.available.has(t))idList.push(t);
    }
  }
  let best=null,bestD=120;
  const records=await Promise.all(idList.map(t=>tile(m,t)));
  records.forEach((g,k)=>{
    for(let i=0;i<g.n;i++){
      if(g.offsets[i]===g.offsets[i+1])continue;
      const ax=g.xy[i*2],ay=g.xy[i*2+1],d=distance(x,y,ax,ay);
      if(d<bestD){
        bestD=d;best={id:idList[k]*m.localBase+i,x:ax,y:ay,metres:d,osm:g.ids[i*2]+g.ids[i*2+1]*2**32};
      }
    }
  });
  if(!best)throw Error('No eligible street vertex within 120 m of a waypoint. Move it closer to a mapped public street.');
  return best;
}
class Queue{
  constructor(){this.entries=[];}
  add(id,cost,score){
    const a=this.entries,node={id,cost,score};let i=a.length;a.push(node);
    while(i>0){const parent=(i-1)>>1;if(a[parent].score<=score)break;a[i]=a[parent];i=parent;}
    a[i]=node;
  }
  pop(){
    const a=this.entries,first=a[0],tail=a.pop();if(!a.length)return first;
    let i=0;
    while(i*2+1<a.length){
      let k=i*2+1;if(k+1<a.length&&a[k+1].score<a[k].score)k++;
      if(a[k].score>=tail.score)break;a[i]=a[k];i=k;
    }
    a[i]=tail;return first;
  }
}
async function path(m,from,to){
  if(from.id===to.id)return [[from.x/1e6,from.y/1e6]];
  const queue=new Queue(),costs=new Map([[from.id,0]]),previous=new Map(),loaded=new Map();
  async function get(t){let g=loaded.get(t);if(!g){g=await tile(m,t);loaded.set(t,g);}return g;}
  await get(Math.floor(from.id/m.localBase));
  queue.add(from.id,0,0);
  while(queue.entries.length){
    const cur=queue.pop();if(cur.cost!==costs.get(cur.id))continue;
    if(cur.id===to.id){
      const points=[];let id=to.id;
      while(id!=null){
        const t=Math.floor(id/m.localBase),g=loaded.get(t),i=id-t*m.localBase;
        points.push([g.xy[i*2]/1e6,g.xy[i*2+1]/1e6]);id=previous.get(id);
      }
      return points.reverse();
    }
    if(previous.size>240000)throw Error('Street search exceeded its local routing limit. Add an intermediate waypoint.');
    const t=Math.floor(cur.id/m.localBase),g=loaded.get(t),i=cur.id-t*m.localBase;
    const x=g.xy[i*2],y=g.xy[i*2+1];
    for(let e=g.offsets[i];e<g.offsets[i+1];e++){
      const id=g.neighbors[e],nt=Math.floor(id/m.localBase),ng=loaded.get(nt)||await get(nt),j=id-nt*m.localBase;
      const ax=ng.xy[j*2],ay=ng.xy[j*2+1],c=cur.cost+distance(x,y,ax,ay);
      if(c<(costs.get(id)??Infinity)){costs.set(id,c);previous.set(id,cur.id);queue.add(id,c,c+distance(ax,ay,to.x,to.y));}
    }
  }
  throw Error('These waypoints have no directed street path. Try a different carriageway or access point.');
}
async function route(points){
  if(!Array.isArray(points)||points.length<2||points.length>32||points.some(p=>p.length!==2||!p.every(Number.isFinite)))
    throw Error('Draw from 2 to 32 finite street waypoints.');
  const m=await manifest(),stops=await Promise.all(points.map(p=>snap(m,p)));
  const coordinates=[];
  for(let i=1;i<stops.length;i++){
    const leg=await path(m,stops[i-1],stops[i]);
    for(let k=i===1?0:1;k<leg.length;k++)coordinates.push(leg[k]);
  }
  if(coordinates.length<2)throw Error('Waypoints resolve to the same street vertex.');
  return {type:'LineString',coordinates,waypoints:points,snapDistancesMetres:stops.map(s=>Math.round(s.metres*10)/10),
    snapNodeIds:stops.map(s=>s.osm),routingSource:'OSM 2025-01-01 directed bus-permitted street graph',
    routingLimits:'Static tagged access and direction. Turn relations, conditional access, vehicle clearance and kerb permissions are unverified.'};
}
self.onmessage=async({data})=>{
  try{self.postMessage({id:data.id,geometry:await route(data.points)});}
  catch(err){self.postMessage({id:data.id,error:err.message||String(err)});}
};
