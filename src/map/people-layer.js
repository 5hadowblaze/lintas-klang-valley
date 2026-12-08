import {sitePath} from '../paths.js';
import {preparePresence} from '../people-model.js';

const featureCollection=features=>({type:'FeatureCollection',features});
const feature=(type,coordinates,properties)=>({type:'Feature',geometry:{type,coordinates},properties});
const inputs=new Map(),presences=new Map(),railIndexes=new WeakMap(),geographies=new WeakMap();
const levels=[
  {key:'authority',label:'Reporting authorities',size:0,stops:[[0,1],[9.75,1],[10.15,0],[24,0]]},
  {key:'grid4',label:'4 km grid',size:4,stops:[[0,0],[9.75,0],[10.15,1],[10.95,1],[11.45,0],[24,0]]},
  {key:'grid2',label:'2 km grid',size:2,stops:[[0,0],[10.95,0],[11.45,1],[12.55,1],[13.05,0],[24,0]]},
  {key:'grid1',label:'1 km grid',size:1,stops:[[0,0],[12.55,0],[13.05,1],[24,1]]},
  {key:'station',label:'Stations',size:0,stops:[[0,1],[24,1]]},
];
const gain='#167a70',loss='#bd673d',neutral='#7b8183',railColor='#41659a';
const compact=new Intl.NumberFormat('en-GB',{notation:'compact',maximumFractionDigits:1});
const sign=n=>Math.abs(n)<.5?'0':(n>0?'+':'-')+compact.format(Math.abs(n));
const normTime=m=>((m%1440)+1440)%1440;
const finite=(n,otherwise=0)=>Number.isFinite(n)?n:otherwise;
function fetchData(filename){
  if(!inputs.has(filename))inputs.set(filename,fetch(sitePath('/data/'+filename)).then(r=>{
    if(!r.ok)throw Error('Could not load '+filename+' ('+r.status+')');
    return r.json();
  }).catch(e=>{inputs.delete(filename);throw e;}));
  return inputs.get(filename);
}
function opacity(level,z){
  const stops=level.stops;
  for(let i=1;i<stops.length;i++)if(z<=stops[i][0]){
    const [a,x]=stops[i-1],[b,y]=stops[i];return x+(y-x)*Math.max(0,(z-a)/(b-a));
  }
  return stops.at(-1)[1];
}
function blend(a,b,f){
  const channels=[1,3,5].map(i=>Math.round(parseInt(a.slice(i,i+2),16)*(1-f)+parseInt(b.slice(i,i+2),16)*f));
  return 'rgb('+channels.join(',')+')';
}
function changeColor(delta,base){
  if(Math.abs(delta)<.5)return neutral;
  const strength=.38+.62*Math.min(1,Math.abs(delta)/Math.max(25,base)*5.5);
  return blend(neutral,delta>0?gain:loss,strength);
}
function unionBox(a,b){
  if(!a)return b.slice();
  return [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[2],b[2]),Math.max(a[3],b[3])];
}
function geographyIndex(geo,runZones){
  if(geographies.has(geo))return geographies.get(geo);
  const byId=new Map(),byLevel=new Map(levels.map(l=>[l.key,[]]));
  const zones=new Map(runZones.map(z=>[z.id,z]));
  for(const z of zones.values()){
    const row={id:z.id,name:z.name,zone:z.id,lon:z.lon,lat:z.lat,level:'authority',kind:'authority',indices:[]};
    byId.set(row.id,row);byLevel.get(row.level).push(row);
  }
  for(const [i,c] of geo.cells.entries()){
    const zone=byId.get(c.zone);if(!zone)continue;
    zone.indices.push(i);
    const box=c.bbox||[c.lon-.0045,c.lat-.0045,c.lon+.0045,c.lat+.0045];
    for(const size of [1,2,4]){
      const id=size===1?c.id:'grid-'+size+':'+c.zone+':'+Math.floor(c.x/size)+':'+Math.floor(c.y/size);
      const key='grid'+size;
      let row=byId.get(id);
      if(!row){row={id,zone:c.zone,name:size===1?c.name:null,kind:'cell',size,level:key,lon:0,lat:0,indices:[],bbox:null};byId.set(id,row);byLevel.get(key).push(row);}
      row.indices.push(i);row.bbox=unionBox(row.bbox,box);row.lon+=c.lon;row.lat+=c.lat;
    }
  }
  for(const v of byId.values())if(v.kind==='cell'){
    v.lon/=v.indices.length;v.lat/=v.indices.length;
    if(v.size>1){
      const named=v.indices.map(i=>geo.cells[i]).filter(c=>c.name);
      named.sort((a,b)=>(a.lon-v.lon)**2+(a.lat-v.lat)**2-((b.lon-v.lon)**2+(b.lat-v.lat)**2));
      if(named.length)v.name=named[0].name+' area';
    }
  }
  const value={byId,byLevel,zones,geo};geographies.set(geo,value);return value;
}
function stationName(s){
  return s.name||s.id;
}
function cellName(row,index,stations){
  if(row.name)return row.name;
  let best=null,metres=row.size*850;
  for(const s of stations){
    const d=Math.hypot((row.lon-s.lon)*111040,(row.lat-s.lat)*111195);
    if(d<metres){best=s;metres=d;}
  }
  const zone=index.zones.get(row.zone)?.name||row.zone;
  row.name=best?'Near '+stationName(best):zone+' · '+row.lat.toFixed(3)+'°N, '+row.lon.toFixed(3)+'°E';
  return row.name;
}
function sum(values,indices){let total=0;for(const i of indices)total+=values[i]||0;return total;}
function prepare(run,geo,rail){
  const key=run.runId||run;
  if(presences.has(key))return presences.get(key);
  const model=preparePresence(run,geo,rail),index=geographyIndex(geo,run.zones);
  const midnight=model.at(0),base=new Map(),maximum={};
  for(const [level,rows] of index.byLevel){
    let max=1;
    for(const row of rows){const n=sum(midnight.cells,row.indices);base.set(row.id,n);max=Math.max(max,n);}
    maximum[level]=max;
  }
  const value={model,index,base,maximum,stations:rail?.stations||[],hourly:null,profiles:new Map()};
  presences.set(key,value);if(presences.size>5)presences.delete(presences.keys().next().value);
  return value;
}
function railIndex(data){
  if(railIndexes.has(data))return railIndexes.get(data);
  const stations=data.stations.map((s,i)=>({...s,index:i,kind:'station',level:'station'}));
  const byId=new Map(stations.map(s=>[s.id,s]));
  function bucket(){return {arrivals:new Float64Array(stations.length),departures:new Float64Array(stations.length),seenIn:new Uint8Array(stations.length),seenOut:new Uint8Array(stations.length),links:[]};}
  const hours=Array.from({length:24},bucket),day=bucket();
  function add(b,o,d,n){
    if(!b||!stations[o]||!stations[d]||!Number.isFinite(n)||n<0)return;
    b.seenOut[o]=1;b.seenIn[d]=1;b.departures[o]+=n;b.arrivals[d]+=n;b.links.push([o,d,n]);
  }
  for(const [o,d,h,n] of data.hourly)add(hours[h],o,d,n);
  for(const [o,d,n] of data.daily)add(day,o,d,n);
  const maximum=bs=>Math.max(1,...bs.flatMap(b=>stations.map(s=>b.arrivals[s.index]+b.departures[s.index])));
  const value={stations,byId,hours,day,maximum:{komuter:maximum(hours),rapid:maximum([day])},date:data.date};
  railIndexes.set(data,value);return value;
}
function linksFromDetail(list,index){
  return (list||[]).map(d=>{const id=d.zone||d.id;return {id,name:index.zones.get(id)?.name||d.name||id,value:finite(d.people)};}).filter(d=>d.value>0);
}
function presenceDetail(data,row,minute,profile=true){
  if(!row)return null;
  const {model,index}=data,ids=row.kind==='authority'?row.id:row.indices.map(i=>index.geo.cells[i].id);
  const d=model.detail(ids,minute);if(!d)return null;
  const midnight=data.base.get(row.id);
  if(profile&&!data.profiles.has(row.id)){
    data.hourly??=Array.from({length:24},(_,h)=>model.at(h*60).cells.slice());
    data.profiles.set(row.id,data.hourly.map(values=>sum(values,row.indices)));
  }
  return {id:row.id,name:cellName(row,index,data.stations),kind:row.kind,zoneId:row.zone,lon:row.lon,lat:row.lat,
    present:d.present,home:midnight,atHome:d.home,atActivity:d.visitors,enRoute:d.travelling,visitors:d.visitors,travelling:d.travelling,residentPopulation:d.residentPopulation,
    midnight,delta:d.present-midnight,arrivals:d.arrivals,departures:d.departures,
    inbound:linksFromDetail(d.topOrigins,index),outbound:linksFromDetail(d.topDestinations,index),residentFlows:d.residentFlows,
    profile:profile?data.profiles.get(row.id):[],sourceLabel:'Modelled people present',
    flowScope:row.kind==='authority'?'Current-hour authority movements':'Current-hour authority movements allocated to this '+row.size+' km area'};
}
function railDetail(data,row,mode,minute){
  if(!row)return null;
  const b=mode==='komuter'?data.hours[Math.floor(minute/60)]:data.day;
  const inbound=[],outbound=[];
  for(const [o,d,n] of b.links){
    if(d===row.index)inbound.push({id:data.stations[o].id,name:stationName(data.stations[o]),value:n});
    if(o===row.index)outbound.push({id:data.stations[d].id,name:stationName(data.stations[d]),value:n});
  }
  const rank=(a,b)=>b.value-a.value||a.name.localeCompare(b.name);
  return {id:row.id,name:stationName(row),kind:'station',zoneId:row.zone,lon:row.lon,lat:row.lat,
    present:null,home:null,delta:null,arrivals:b.seenIn[row.index]?b.arrivals[row.index]:null,departures:b.seenOut[row.index]?b.departures[row.index]:null,inbound:inbound.sort(rank),outbound:outbound.sort(rank),
    profile:mode==='komuter'?data.hours.map(h=>h.seenIn[row.index]||h.seenOut[row.index]?h.departures[row.index]+h.arrivals[row.index]:null):[],
    sourceLabel:(mode==='komuter'?'Observed Komuter transaction hour':'Observed Rapid Rail day')+' · '+data.date,
    flowScope:mode==='komuter'?'Matched station pairs in this published transaction hour':'Matched station pairs for the full published day'};
}
function curve(a,b,zoom,color,value,max,origin,destination,phase='station'){
  const lat=(a.lat+b.lat)/2,scale=Math.cos(lat*Math.PI/180),dx=(b.lon-a.lon)*scale,dy=b.lat-a.lat;
  const length=Math.hypot(dx,dy);if(length<.00005)return [];
  const cx=(a.lon+b.lon)/2-dy*.14/scale,cy=(a.lat+b.lat)/2+dx*.14;
  const at=t=>[(1-t)**2*a.lon+2*t*(1-t)*cx+t*t*b.lon,(1-t)**2*a.lat+2*t*(1-t)*cy+t*t*b.lat];
  const coordinates=Array.from({length:17},(_,i)=>at(i/16)),p=at(.64),q=at(.66);
  const ux=(q[0]-p[0])*scale,uy=q[1]-p[1],mag=Math.hypot(ux,uy)||1;
  const size=Math.min(length*(phase==='station'?.08:.23),360*scale/(512*2**zoom)*(phase==='station'?9:13));
  const vx=ux/mag*size,vy=uy/mag*size;
  const props={color,width:1.1+3*Math.sqrt(value/Math.max(1,max)),value,origin,destination,phase};
  const triangle=[p,[p[0]-(vx+vy*.42)/scale,p[1]-vy+vx*.42],[p[0]-(vx-vy*.42)/scale,p[1]-vy-vx*.42],p];
  return [feature('LineString',coordinates,props),feature('Polygon',[triangle],props)];
}

const sourceIds=['people-points','people-cells','people-links','people-focus'];
function faded(level,value){
  return ['interpolate',['linear'],['zoom'],...level.stops.flatMap(([z,v])=>[z,v*value])];
}
function install(map){
  for(const id of sourceIds)map.addSource(id,{type:'geojson',data:featureCollection([]),maxzoom:15,tolerance:.2});
  map.addLayer({id:'people-extent',source:'people-cells',type:'fill',minzoom:12.55,
    paint:{'fill-color':['get','color'],'fill-opacity':['interpolate',['linear'],['zoom'],12.55,0,13.05,.12,16,.2],'fill-outline-color':'#526a62'}});
  map.addLayer({id:'people-connections',source:'people-links',type:'line',filter:['==',['geometry-type'],'LineString'],
    paint:{'line-color':['get','color'],'line-width':['get','width'],'line-opacity':.89}});
  map.addLayer({id:'people-directions',source:'people-links',type:'fill',filter:['all',['==',['geometry-type'],'Polygon'],['==',['get','phase'],'station']],
    paint:{'fill-color':['get','color'],'fill-opacity':1}});
  for(const l of levels){
    const filter=['==',['get','level'],l.key];
    map.addLayer({id:'people-bubble-'+l.key,source:'people-points',type:'circle',filter,
      layout:{'circle-sort-key':['get','sort']},
      paint:{'circle-radius':['get','radius'],'circle-color':['get','color'],'circle-opacity':faded(l,.73),
        'circle-stroke-width':1.4,'circle-stroke-color':'#fffcf3','circle-stroke-opacity':faded(l,.97)}});
    if(l.key!=='station')map.addLayer({id:'people-midnight-'+l.key,source:'people-points',type:'circle',filter,
      paint:{'circle-radius':['get','midRadius'],'circle-opacity':0,'circle-stroke-width':1,
        'circle-stroke-color':'#304c45','circle-stroke-opacity':faded(l,.83)}});
  }
  map.addLayer({id:'people-resident-directions',source:'people-links',type:'fill',
    filter:['all',['==',['geometry-type'],'Polygon'],['!=',['get','phase'],'station']],
    paint:{'fill-color':['get','color'],'fill-outline-color':'#fff8ea','fill-opacity':1}});
  map.addLayer({id:'people-selected',source:'people-focus',type:'circle',
    paint:{'circle-radius':['get','radius'],'circle-opacity':0,'circle-stroke-width':2.4,'circle-stroke-color':'#222f36'}});
  for(const l of levels)map.addLayer({id:'people-name-'+l.key,source:'people-points',type:'symbol',filter:['==',['get','level'],l.key],
    layout:{'text-field':['get','label'],'text-font':['regular'],'text-size':l.key==='authority'?13:11,
      'text-max-width':12,'text-line-height':1.08,'text-padding':3,'text-justify':'center','symbol-sort-key':['get','sort'],
      'text-allow-overlap':false,'text-ignore-placement':false,
      ...(l.key==='authority'?{'text-variable-anchor':['center','top','bottom','left','right'],'text-radial-offset':.3}:{})},
    paint:{'text-color':'#162e2c','text-halo-color':'#fffdf3','text-halo-width':1.8,'text-opacity':faded(l,1)}});
}
function radius(level,value,maximum,zoom){
  // Preserve relative areas while keeping authorities separable on a whole-valley phone view.
  const scale=level==='authority'?Math.max(.32,Math.min(1,2**((zoom-9.55)*.72))):1;
  const max=(level==='authority'?49:level==='grid1'?31:30)*scale;
  return Math.max(2.3,Math.min(max*1.8,max*Math.sqrt(Math.max(0,value)/Math.max(maximum,1))));
}
function visibleRows(rows,map){
  const b=map.getBounds(),dw=(b.getEast()-b.getWest())*.25,dh=(b.getNorth()-b.getSouth())*.25;
  const west=b.getWest()-dw,east=b.getEast()+dw,south=b.getSouth()-dh,north=b.getNorth()+dh;
  return rows.filter(r=>r.bbox?r.bbox[2]>=west&&r.bbox[0]<=east&&r.bbox[3]>=south&&r.bbox[1]<=north:
    r.lon>=west&&r.lon<=east&&r.lat>=south&&r.lat<=north);
}
function network(mode){return mode==='komuter'?'komuter':'rapid-rail';}
function boxPolygon([w,s,e,n]){return [[[w,s],[e,s],[e,n],[w,n],[w,s]]];}
function linksFor(detail,lookup,zoom,phase){
  if(!detail)return [];
  if(phase){
    const rows=(detail.residentFlows?.[phase]||[]).filter(p=>p.count>0&&p.id!==detail.zoneId&&lookup(p.id));
    const max=Math.max(1,...rows.map(p=>p.count));
    return rows.flatMap(p=>{
      const other=lookup(p.id),outward=phase==='outbound';
      const a=outward?detail:other,b=outward?other:detail;
      return curve(a,b,zoom,outward?loss:gain,p.count,max,a.id,b.id,phase);
    });
  }
  const select=list=>list.filter(p=>p.id!==detail.id&&p.value>0&&lookup(p.id)).slice(0,4);
  const incoming=select(detail.inbound),outgoing=select(detail.outbound);
  const max=Math.max(1,...incoming.map(p=>p.value),...outgoing.map(p=>p.value));
  return [...incoming.flatMap(p=>curve(lookup(p.id),detail,zoom,gain,p.value,max,p.id,detail.id)),
    ...outgoing.flatMap(p=>curve(detail,lookup(p.id),zoom,loss,p.value,max,detail.id,p.id))];
}


// The dots show direction at a legible display speed, independent of the model clock.
// A transparent canvas reprojects a few short paths during camera motion without
// rebuilding regional GeoJSON tiles on each animation frame.
function residentParticles(map){
  const preference=window.matchMedia('(prefers-reduced-motion: reduce)');
  let reduced=preference.matches;
  let canvas=null,context=null,paths=[],pending=0,lastPaint=0,count=0,frame=0,sample=null;
  function clear(){
    cancelAnimationFrame(pending);pending=0;
    canvas?.remove();canvas=null;context=null;count=0;sample=null;
  }
  function paint(now){
    if(!canvas)return;
    if(reduced||document.hidden){clear();return;}
    pending=requestAnimationFrame(paint);
    if(now-lastPaint<32)return;
    lastPaint=now;frame++;
    const host=map.getCanvas(),width=host.clientWidth,height=host.clientHeight;
    if(!width||!height)return;
    const ratio=Math.min(2,window.devicePixelRatio||1);
    if(canvas.width!==Math.round(width*ratio)||canvas.height!==Math.round(height*ratio)){
      canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);
    }
    context.setTransform(ratio,0,0,ratio,0,0);context.clearRect(0,0,width,height);
    count=0;sample=null;
    for(const path of paths){
      for(let i=0;i<path.dots;i++){
        const fraction=(now/path.duration+path.seed+i/path.dots)%1;
        const index=fraction*(path.vertices.length-1),segment=Math.floor(index),local=index-segment;
        const a=path.vertices[segment],b=path.vertices[segment+1],coordinate=[a[0]+(b[0]-a[0])*local,a[1]+(b[1]-a[1])*local];
        const point=map.project(coordinate);
        if(point.x<0||point.y<0||point.x>width||point.y>height)continue;
        context.beginPath();context.arc(point.x,point.y,path.radius,0,Math.PI*2);
        context.fillStyle=path.color;context.fill();
        context.strokeStyle='#fffcf2';context.lineWidth=1.4;context.stroke();count++;
        if(!sample)sample={origin:path.origin,destination:path.destination,fraction,coordinate};
      }
    }
  }
  function sync(){
    if(!paths.length||reduced||document.hidden){clear();return;}
    if(canvas)return;
    canvas=document.createElement('canvas');canvas.className='people-flow-particles';
    canvas.setAttribute('aria-hidden','true');
    Object.assign(canvas.style,{position:'absolute',inset:'0',width:'100%',height:'100%',pointerEvents:'none'});
    context=canvas.getContext('2d');if(!context){clear();return;}
    map.getCanvasContainer().append(canvas);pending=requestAnimationFrame(paint);
  }
  const onPreference=event=>{reduced=event.matches;sync();};
  document.addEventListener('visibilitychange',sync);preference.addEventListener('change',onPreference);
  return {
    set(lines){
      const max=Math.max(1,...lines.map(line=>line.properties.value));
      paths=lines.map(({geometry,properties:p},i)=>{
        const share=Math.sqrt(p.value/max);
        return {vertices:geometry.coordinates,origin:p.origin,destination:p.destination,color:p.color,
          dots:1+Math.round(3*share),radius:2.2+1.3*share,duration:3500+i*177,seed:i*.181};
      });
      sync();
    },
    status:()=>({particleCount:count,particleFrame:frame,particleSample:sample,reducedMotion:reduced}),
    destroy(){clear();document.removeEventListener('visibilitychange',sync);preference.removeEventListener('change',onPreference);},
  };
}

export function createPeopleLayer(map,events){
  const particles=residentParticles(map);
  let flowPhase=null,flowRoutes=[],flowKey='';
  let frameSelection=false;
  let mode=null,run=null,minute=480,selected=null,data=null,error=null,revision=0,installed=false,destroyed=false;
  let timer=null,dirty=false,lastPaint=-Infinity,lastKey='',lastResolution='',pointCount=0,flowCount=0,renderMinute=null,visibleLevels=[];
  let optionRows=[],optionList=[],defaultId=null,pickLayers=[],rendered=new Map(),detailCache=null;
  const notify=()=>events.onPeopleUpdate?.();
  const put=(id,fs)=>map.getSource(id)?.setData(featureCollection(fs));
  function clear(){
    if(installed)for(const id of sourceIds)put(id,[]);
    particles.set([]);flowPhase=null;flowRoutes=[];flowKey='';
    lastKey='';lastResolution='';pointCount=flowCount=0;renderMinute=null;visibleLevels=[];pickLayers=[];rendered.clear();
  }
  function lookup(id){
    if(!data)return null;
    if(mode==='presence')return data.index.byId.get(id);
    const r=data.byId.get(id);
    return r?.network===network(mode)?r:null;
  }
  function detail(id,profile=true){
    if(!data||!mode)return null;
    const row=lookup(id||selected||defaultId);if(!row)return null;
    const t=Math.floor(minute),key=[mode,row.id,mode==='rapid'?'daily':mode==='komuter'?Math.floor(t/60):t].join('/');
    if(detailCache?.key===key)return detailCache.value;
    const value=mode==='presence'?presenceDetail(data,row,t,profile):railDetail(data,row,mode,t);
    if(profile)detailCache={key,value};
    return value;
  }
  function render(){
    timer=null;
    if(!data||!mode||destroyed)return;
    const zoom=map.getZoom(),t=Math.floor(minute),hour=Math.floor(t/60),presence=mode==='presence';
    const active=presence?levels.slice(0,4).filter(l=>opacity(l,zoom)>0):[levels[4]];
    const primary=active.reduce((a,b)=>opacity(a,zoom)>opacity(b,zoom)?a:b);
    const key=mode+'|'+(presence?t:mode==='komuter'?hour:'day')+'|'+selected;
    if(!dirty&&key===lastKey)return;
    dirty=false;lastKey=key;lastPaint=performance.now();renderMinute=t;visibleLevels=active.map(l=>l.key);
    pickLayers=active.slice().sort((a,b)=>opacity(b,zoom)-opacity(a,zoom)).map(l=>'people-bubble-'+l.key);
    const points=[],cells=[],focus=[];rendered=new Map();
    const snap=presence?data.model.at(t):null,bucket=presence?null:mode==='komuter'?data.hours[hour]:data.day;
    for(const l of active){
      const maximum=data.maximum[presence?l.key:mode],rows=presence?data.index.byLevel.get(l.key):optionRows;
      for(const r of visibleRows(rows,map)){
        const mid=presence?data.base.get(r.id):0;
        const n=presence?sum(snap.cells,r.indices):bucket.arrivals[r.index]+bucket.departures[r.index];
        const missing=!presence&&!bucket.seenIn[r.index]&&!bucket.seenOut[r.index];
        const delta=n-mid,rad=radius(l.key,n,maximum,zoom),color=presence?changeColor(delta,mid):missing?'#dadbd4':railColor;
        const name=presence?cellName(r,data.index,data.stations):stationName(r);
        const text=presence?sign(delta):missing?'No matched row':compact.format(n)+' trips';
        const label=(r.id===selected||rad>7||l.key==='authority')?name+'\n'+text:'';
        const props={id:r.id,name,level:l.key,color,label,sort:r.id===selected?-1e12:-n,
          radius:rad,midRadius:radius(l.key,mid,maximum,zoom),value:n,delta:presence?delta:null,missing};
        points.push(feature('Point',[r.lon,r.lat],props));rendered.set(r.id,props);
        if(l.key==='grid1'&&r.bbox)cells.push(feature('Polygon',boxPolygon(r.bbox),{id:r.id,color}));
      }
    }
    const row=lookup(selected),drawn=rendered.get(selected);
    if(row&&drawn)focus.push(feature('Point',[row.lon,row.lat],{radius:drawn.radius+3}));
    const nextFlowKey=[mode,selected,mode==='rapid'?'day':hour,zoom.toFixed(2)].join('/');
    if(nextFlowKey!==flowKey){
      flowKey=nextFlowKey;
      flowPhase=row&&presence?(hour<12?'outbound':'returning'):null;
      const links=row?linksFor(detail(selected,false),lookup,zoom,flowPhase):[];
      const lines=links.filter(f=>f.geometry.type==='LineString');
      flowRoutes=lines.map(({properties:p})=>({origin:p.origin,destination:p.destination,count:p.value}));
      flowCount=lines.length;put('people-links',links);
      particles.set(flowPhase?lines:[]);
      // Frame a phone's first regional selection above its card. Keep the camera
      // steady across hour changes so the outward and return paths can be compared.
      if(frameSelection && flowPhase && row.kind==='authority' && lines.length &&
          map.getZoom()<9.5 && map.getContainer().clientWidth>=260 &&
          map.getContainer().clientHeight>=380 && matchMedia('(max-width: 760px)').matches) {
        const coordinates=lines.flatMap(line=>line.geometry.coordinates);
        const lon=coordinates.map(p=>p[0]),lat=coordinates.map(p=>p[1]);
        const bounds=[[Math.min(...lon),Math.min(...lat)],[Math.max(...lon),Math.max(...lat)]];
        const camera=map.cameraForBounds(bounds,{maxZoom:9.6,bearing:0,padding:{
          left:34,right:42,top:92,bottom:Math.min(194,map.getContainer().clientHeight*.32),
        }});
        if(camera)map.easeTo({...camera,pitch:0,duration:matchMedia('(prefers-reduced-motion: reduce)').matches?0:540});
      }
      frameSelection=false;
    }
    pointCount=points.length;
    put('people-points',points);put('people-cells',cells);put('people-focus',focus);
    if(lastResolution!==primary.label){lastResolution=primary.label;notify();}
  }
  function schedule(force=false){
    if(!mode||!data||destroyed)return;
    if(force)dirty=true;
    if(timer!==null)return;
    timer=setTimeout(render,Math.max(0,160-(performance.now()-lastPaint)));
  }
  const onMove=()=>schedule(true);
  map.on('move',onMove);map.on('moveend',onMove);
  async function refresh(){
    const token=++revision;detailCache=null;error=null;data=null;defaultId=null;optionList=[];optionRows=[];clear();
    notify();if(!mode||mode==='presence'&&!run)return;
    try{
      if(!installed){install(map);installed=true;}
      let next;
      if(mode==='presence'){
        const [g,r]=await Promise.all([fetchData('people-geography.json'),fetchData('people-rail.json')]);
        if(destroyed||token!==revision)return;
        next=prepare(run,g,r);
      }else next=railIndex(await fetchData('people-rail.json'));
      if(destroyed||token!==revision)return;
      data=next;
      optionRows=mode==='presence'?data.index.byLevel.get('authority'):data.stations.filter(s=>s.network===network(mode));
      optionList=optionRows.map(r=>({id:r.id,name:r.name})).sort((a,b)=>a.name.localeCompare(b.name));
      defaultId=mode==='presence'?'kuala-lumpur':mode==='komuter'?'ktmb:19100':'rkl:KJ15';
      if(!lookup(defaultId))defaultId=optionList[0]?.id;
      if(!lookup(selected))selected=null;
      dirty=true;render();
    }catch(e){if(!destroyed&&token===revision){data=null;error=e.message;notify();}}
  }
  function select(id){
    if(id&&data&&!lookup(id))return false;
    if(selected!==id){selected=id||null;frameSelection=!!selected;detailCache=null;schedule(true);}
    return true;
  }
  function hit(point,emit){
    if(!mode||!data||!pickLayers.length)return false;
    // A visually dominant hierarchy wins during the zoom crossfade, then the nearest centre.
    let target=null;
    for(const layer of pickLayers){
      const hits=map.queryRenderedFeatures(point,{layers:[layer]});
      hits.sort((a,b)=>map.project(a.geometry.coordinates).dist(point)-map.project(b.geometry.coordinates).dist(point));
      if(hits.length){target=hits[0];break;}
    }
    if(!target&&visibleLevels.includes('grid1')){
      const hits=map.queryRenderedFeatures(point,{layers:['people-extent']});
      const c=map.unproject(point);
      hits.sort((a,b)=>{const x=lookup(a.properties.id),y=lookup(b.properties.id);
        return Math.hypot(x.lon-c.lng,x.lat-c.lat)-Math.hypot(y.lon-c.lng,y.lat-c.lat);});target=hits[0];
    }
    if(!target)return false;
    if(emit){select(target.properties.id);events.onPeoplePick?.(detail(target.properties.id));}
    return true;
  }
  function status(options){
    const result={mode,ready:!!data,error,resolution:lastResolution,selectedId:selected,defaultId,pointCount,flowCount,
      levels:visibleLevels,renderMinute,flowPhase,flowRoutes,...particles.status(),selectedPoint:rendered.get(selected||defaultId)||null};
    if(options?.rendered&&data&&pickLayers.length){
      const distinct=layers=>new Set(map.queryRenderedFeatures(undefined,{layers}).map(f=>f.properties.id)).size;
      result.renderedPoints=distinct(pickLayers);
      result.renderedLabels=distinct(visibleLevels.map(key=>'people-name-'+key));
      result.renderedArrows=new Set(map.queryRenderedFeatures(undefined,{layers:[
        mode==='presence'?'people-resident-directions':'people-directions'
      ]}).map(f=>f.properties.origin+'/'+f.properties.destination)).size;
    }
    return result;
  }
  return {
    setMode(value){if(value!==null&&!['presence','komuter','rapid'].includes(value))return;
      if(mode===value&&!error)return;mode=value;selected=null;void refresh();},
    setRun(next){const same=run===next||(run?.runId&&run.runId===next?.runId);run=next;if(mode==='presence'&&!same)void refresh();},
    setTime(value){minute=normTime(value);schedule();},
    setSelection:select,pick:hit,detail,options:()=>optionList,
    status,
    destroy(){destroyed=true;revision++;clearTimeout(timer);particles.destroy();map.off('move',onMove);map.off('moveend',onMove);},
  };
}
