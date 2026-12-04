import {sitePath} from '../paths.js';
const cache=new Map();
let availability;
const RAD=Math.PI/180;
const tileX=(x,z)=>Math.max(0,Math.min(2**z-1,Math.floor((x+180)/360*2**z)));
const tileY=(y,z)=>Math.max(0,Math.min(2**z-1,Math.floor((1-Math.asinh(Math.tan(y*RAD))/Math.PI)/2*2**z)));
const envelope=[100.94,2.4,102.12,3.67];
function visibleTiles(bounds,zoom){
  const [w,s,e,n]=[Math.max(envelope[0],bounds.getWest()),Math.max(envelope[1],bounds.getSouth()),Math.min(envelope[2],bounds.getEast()),Math.min(envelope[3],bounds.getNorth())];
  if(w>e||s>n)return [];
  let z=Math.max(6,Math.min(12,Math.floor(zoom)-2));
  while(z>6&&(tileX(e,z)-tileX(w,z)+1)*(tileY(s,z)-tileY(n,z)+1)>12)z--;
  const result=[];
  for(let x=tileX(w,z);x<=tileX(e,z);x++)for(let y=tileY(n,z);y<=tileY(s,z);y++)result.push([z,x,y].join('/'));
  return result;
}
function read(key){
  if(cache.has(key))return cache.get(key);
  const task=fetch(key).then(async r=>{
    if(!r.ok || !r.headers.get('content-type')?.includes('json'))throw Error('Window unavailable');
    return r.json();
  }).catch(e=>{cache.delete(key);throw e;});
  cache.set(key,task);
  if(cache.size>140)cache.delete(cache.keys().next().value);
  return task;
}
export function dynamicWindows(onWindow){
  if(import.meta.env.VITE_PAGES==='true')return {
    update(){},invalidate(){},destroy(){},state(){return 'packaged regional replay';}
  };
  let lastKey=null,seq=0,enabled=false,retryAt=0,state='checking';
  availability??=fetch(sitePath('/api/v1/map-window-manifest')).then(r=>r.ok&&r.headers.get('content-type')?.includes('json')?r.json():null).catch(()=>null);
  availability.then(doc=>{enabled=doc?.version===1;state=enabled?'ready':'offline replay';});
  return {
    update(run,bounds,zoom,minute,period){
      if(!enabled||!run||performance.now()<retryAt)return;
      const tiles=visibleTiles(bounds,zoom),bucket=Math.min(119,Math.max(0,Math.floor(minute/15)));
      const prefix=sitePath('/api/v1/runs/'+encodeURIComponent(run.runId)+'/map-tiles/');
      const key=run.runId+'|'+period+'|'+bucket+'|'+tiles.join(':');
      if(lastKey===key)return;
      lastKey=key;const token=++seq;state='loading';
      const url=(tile,b)=>prefix+tile+'/'+b+'?period='+period;
      Promise.all(tiles.map(t=>read(url(t,bucket)))).then(pages=>{
        if(token!==seq)return;
        const links=new Map(),vehicles=new Map();
        for(const page of pages){
          if(page.runId!==run.runId||page.startMinute!==bucket*15||page.period!==period)throw Error('Mismatched map window');
          for(const m of page.metrics)links.set(m.id,m);
          for(const v of page.native.vehicleSegments){
            if(!vehicles.has(v.id))vehicles.set(v.id,{...v,byTime:new Map()});
            const record=vehicles.get(v.id);
            for(const s of v.segments)record.byTime.set([s.linkId,s.startMinute,s.endMinute].join('|'),s);
          }
        }
        const records=[...vehicles.values()].map(({byTime,...v})=>({...v,segments:[...byTime.values()].sort((a,b)=>a.startMinute-b.startMinute)}));
        onWindow({runId:run.runId,period,bucket,linkIds:new Set(links.keys()),metrics:links,native:pages[0]?.native.available?{weight:pages[0].native.weight,vehicleSegments:records}:null,tiles:tiles.length});
        state='streamed';
        if(bucket<119)for(const t of tiles)read(url(t,bucket+1)).catch(()=>{});
      }).catch(()=>{if(token===seq){retryAt=performance.now()+5000;lastKey=null;state='offline replay';onWindow(null);}});
    },
    invalidate(){seq++;lastKey=null;},
    state(){return state;},
    destroy(){seq++;enabled=false;}
  };
}
