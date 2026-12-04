// The clock uses local service-day minutes. Arc lengths use metres in a local
// tangent plane; direction and stop order follow the provider's coordinates.
const metres = 111195;
const longitudeScale = lat => metres * Math.cos(lat*Math.PI/180);
export const palette = {walk:'#41634e',wheelchair:'#4f775b',cycle:'#46856d',micromobility:'#497e77',motorcycle:'#684d62',car:'#44525c',taxi:'#c38b2c',bus:'#ce7639',rail:'#3b63b3',freight:'#8e6244',van:'#8e6244',lorry:'#775e5a'};
const pathCache = new WeakMap();
export function measured(coords) {
  if (!Array.isArray(coords)||coords.length===0) return null;
  let path=pathCache.get(coords);
  if(path) return path;
  const distances=[0];
  const dx=longitudeScale(coords[0][1]);
  for(let i=1;i<coords.length;i++) distances.push(distances[i-1]+Math.hypot((coords[i][0]-coords[i-1][0])*dx,(coords[i][1]-coords[i-1][1])*metres));
  path={coords,distances,length:distances.at(-1),dx};
  pathCache.set(coords,path);
  return path;
}
function edgeAt(path,distance) {
  let lo=1,hi=path.distances.length-1;
  while(lo<hi){ const mid=(lo+hi)>>1; if(path.distances[mid]<distance)lo=mid+1;else hi=mid; }
  return lo;
}
function pointAt(path,distance){
  if(!path.length) return path.coords[0];
  const d=Math.min(path.length,Math.max(0,distance));
  const i=edgeAt(path,d), a=path.coords[i-1],b=path.coords[i];
  const t=(d-path.distances[i-1])/(path.distances[i]-path.distances[i-1]||1);
  return [a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];
}
export function samplePath(coords,fraction,left=0){
  const path=measured(coords);
  if(!path) return null;
  const distance=Math.max(0,Math.min(1,fraction))*path.length;
  const p=pointAt(path,distance);
  const a=pointAt(path,distance-2), b=pointAt(path,distance+2);
  const heading=Math.atan2((b[0]-a[0])*path.dx,(b[1]-a[1])*metres);
  return {coordinates:[p[0]-left*Math.cos(heading)/path.dx,p[1]+left*Math.sin(heading)/metres],heading};
}
export function pathStopDistances(path,stops){
  if(!stops.length||path.coords.length<2)return stops.map(()=>0);
  const edges=path.coords.length-1,history=new Int32Array(stops.length*edges),alongRows=[];
  let previousCost=new Float64Array(edges),previousAlong=new Float64Array(edges);
  // A route can pass the same junction twice. Optimize the entire ordered
  // sequence so an early stop cannot consume the later loop of the shape.
  for(let j=0;j<stops.length;j++){
    const p=stops[j],along=new Float64Array(edges),cost=new Float64Array(edges);
    let best=Infinity,bestAt=-1;
    for(let i=0;i<edges;i++){
      const a=path.coords[i],b=path.coords[i+1],x=(b[0]-a[0])*path.dx,y=(b[1]-a[1])*metres;
      const sx=(p[0]-a[0])*path.dx,sy=(p[1]-a[1])*metres;
      const t=Math.max(0,Math.min(1,(sx*x+sy*y)/(x*x+y*y||1)));
      const d=Math.hypot(t*x-sx,t*y-sy);
      along[i]=path.distances[i]+t*(path.distances[i+1]-path.distances[i]);
      let predecessor=bestAt,score=best;
      if(j===0){score=0;predecessor=-1;}
      else if(previousAlong[i]<=along[i]+1e-7 && previousCost[i]<score){score=previousCost[i];predecessor=i;}
      cost[i]=score+(d<40?d*d:80*d-1600);
      history[j*edges+i]=predecessor;
      if(previousCost[i]<best){best=previousCost[i];bestAt=i;}
    }
    alongRows.push(along);previousAlong=along;previousCost=cost;
  }
  let index=0;
  for(let i=1;i<edges;i++)if(previousCost[i]<previousCost[index])index=i;
  const result=new Array(stops.length);
  for(let j=stops.length-1;j>=0;j--){
    result[j]=alongRows[j][index];index=history[j*edges+index];
  }
  return result;
}
export function prepareSchedules(patterns,routes,stops) {
  const byRoute=new Map(routes.features.map(r=>[String(r.properties.id),r]));
  const byStop=new Map(stops.features.map(s=>[String(s.properties.id),s]));
  const schedules=[];
  for(const [id,p] of Object.entries(patterns||{})){
    const route=byRoute.get(id);
    if(!route || !p.stopIds || !p.departures?.length)continue;
    const coords=route.geometry.coordinates;
    const selected=p.stopIds.map(k=>byStop.get(String(k))?.geometry.coordinates);
    if(selected.some(x=>!x) || !coords.length)continue;
    const path=measured(coords);
    const offsets=pathStopDistances(path,selected);
    const first=p.departures[0];
    const departures=p.departures.map(t=>t-first), arrivals=p.arrivals.map(t=>t-first);
    const starts=new Set(p.starts||[]);
    for(const f of p.frequencies||[]){
      if(f.headway<=0)continue;
      for(let s=f.start;s<f.end;s+=f.headway) starts.add(s);
    }
    schedules.push({id,stopIds:p.stopIds,routeId:p.routeId,name:route.properties.name,stopCoordinates:selected,coords,arrivals,departures,
      offsets:offsets.map(d=>d/(path.length||1)),starts:[...starts].sort((a,b)=>a-b),mode:route.properties.mode,
      duration:Math.max(...arrivals,...departures),serviceDate:p.serviceDate,geometrySource:p.geometrySource});
  }
  return schedules;
}
export function scheduledFraction(pattern,elapsed) {
  const {arrivals,departures,offsets}=pattern;
  for(let i=0;i<departures.length;i++){
    if(elapsed<=departures[i]) return offsets[i];
    if(i+1<arrivals.length && elapsed<arrivals[i+1]){
      const f=(elapsed-departures[i])/(arrivals[i+1]-departures[i]||1);
      // Accelerate from and brake into each stop; exact event times are fixed.
      const eased=f*f*(3-2*f);
      return offsets[i]+(offsets[i+1]-offsets[i])*eased;
    }
  }
  return offsets.at(-1);
}
export function scheduledVehicle(pattern,start,minute){
  const elapsed=minute*60-start;
  if(elapsed<0||elapsed>pattern.duration)return null;
  const sample=samplePath(pattern.coords,scheduledFraction(pattern,elapsed));
  return sample&&{...sample,id:pattern.id+'@'+start,name:pattern.name,mode:pattern.mode,source:'Scheduled',
    sourceType:'Scheduled · '+pattern.serviceDate+' weekday proxy',serviceDate:pattern.serviceDate,
    startMinute:start/60,geometrySource:pattern.geometrySource,routeId:pattern.id,coordinatesPath:pattern.coords};
}
export function scheduleActors(patterns,minute,allowed,bounds) {
  const actors=[];
  for(const p of patterns){
    if(!allowed(p.mode))continue;
    for(const start of p.starts){
      if(start>minute*60)break;
      const actor=scheduledVehicle(p,start,minute);
      if(!actor||!bounds.contains(actor.coordinates))continue;
      actors.push(actor);
      if(actors.length>=240)return actors;
    }
  }
  return actors;
}
const roadModes=new Set(['car','motorcycle','taxi','van','lorry','freight','bus']);
const vehicleTiming=new WeakMap();
const gapMetres=(a,b)=>Math.hypot((a[0]-b[0])*longitudeScale(a[1]),(a[1]-b[1])*metres);

// Align representative vehicle runtime to the stop-by-stop proportions of its
// matching publisher trip. A model departure retains its own synthetic clock.
export function attachTimings(journey,patterns){
  if(!patterns.length)return;
  for(const vehicle of journey.vehicles||[]){
    if(!['bus','rail'].includes(vehicle.mode)||vehicleTiming.has(vehicle))continue;
    const leg=(journey.legs||[]).find(l=>l.vehicleId===vehicle.id);
    if(!leg?.serviceId||!vehicle.coordinates?.length)continue;
    const id=String(leg.serviceId).replace(/^feeder-/,'');
    const coords=vehicle.coordinates,a=coords[0],b=coords.at(-1);
    let best=null,err=260;
    for(const p of patterns){
      if(p.mode!==vehicle.mode||!(p.routeId===id||p.routeId?.endsWith(':'+id)))continue;
      for(let i=0;i<p.stopCoordinates.length-1;i++){
        const d1=gapMetres(a,p.stopCoordinates[i]);if(d1>130)continue;
        for(let k=i+1;k<p.stopCoordinates.length;k++){
          const d2=gapMetres(b,p.stopCoordinates[k]);
          if(d2<=130&&d1+d2<err){best={p,i,k};err=d1+d2;}
        }
      }
    }
    if(!best)continue;
    const {p,i,k}=best,base=p.departures[i],duration=p.arrivals[k]-base;
    if(duration<=0)continue;
    const path=measured(coords);
    const offsets=pathStopDistances(path,p.stopCoordinates.slice(i,k+1)).map(d=>d/(path.length||1));
    offsets[0]=0;offsets[offsets.length-1]=1;
    const arrivals=p.arrivals.slice(i,k+1).map(t=>(t-base)/duration);
    const departures=p.departures.slice(i,k+1).map(t=>(t-base)/duration);
    vehicleTiming.set(vehicle,{offsets,arrivals,departures,date:p.serviceDate});
  }
}
export function sampleMovement(segment,minute,vehicle=segment){
  const start=Number(segment.startMinute),end=Number(segment.endMinute),duration=end-start;
  const dwell=Number(segment.waitMinutes||0),loading=Math.max(0,Number(segment.loadingMinutes||0));
  const parking=Math.max(0,Number(segment.parkingMinutes||0)),hold=loading+parking;
  const mode=segment.mode||'car',timing=vehicleTiming.get(vehicle);
  let fraction=(minute-start-dwell)/Math.max(.0001,duration-dwell-hold);
  let state=segment.role,source=segment.schematic?'Modelled · schematic geometry':'Modelled';
  if(timing){
    const f=Math.max(0,Math.min(1,fraction));
    const atStation=timing.arrivals.some((arr,i)=>i>0&&i<timing.arrivals.length-1&&arr<=f&&f<timing.departures[i]);
    fraction=scheduledFraction(timing,f);
    state=atStation?'station dwell':segment.role;
    source='Modelled · GTFS stop-time proxy';
  }
  const waiting=dwell>0&&minute<start+dwell;
  if(waiting)state='waiting';
  else if(loading&&minute>=end-loading)state='loading';
  else if(parking&&minute>=end-parking)state='parking';
  const coords=vehicle.coordinates||segment.coordinates;
  const offset=roadModes.has(mode)&&!segment.oneway&&!waiting?1.5:0;
  const sample=samplePath(coords,fraction,offset);
  return sample&&{...sample,mode,role:segment.role,source,sourceType:source,geometrySource:segment.geometrySource,serviceDate:timing?.date,
    startMinute:start,endMinute:end,coordinatesPath:coords,vehicleId:segment.vehicleId||vehicle.id,serviceId:segment.serviceId,waiting,
    occupancy:segment.occupancy,loadingMinutes:loading,state};
}
export function vehiclePhases(journey){
  const selected=journey.vehicles?.filter(v=>v.id===journey.id);
  return selected?.length?{...journey,legs:selected,followVehicle:true}:journey;
}
const transferCache=new WeakMap();
export function transferAlignment(leg,vehicle){
  const cached=transferCache.get(leg);if(cached?.vehicle===vehicle)return cached;
  const provided=Array.isArray(leg.transferCoordinates)&&leg.transferCoordinates.length>=2;
  const coordinates=provided?leg.transferCoordinates:[leg.coordinates[0],vehicle.coordinates[0]];
  const source=leg.transferGeometrySource||'Schematic station access';
  const mapped=provided&&/^osm pedestrian network/i.test(source);
  const path=measured(coordinates),offsets=leg.transferEndpointOffsets||{};
  const start=mapped&&offsets.startMetres>0.1?1:0,end=coordinates.length-1-(mapped&&offsets.endMetres>0.1?1:0);
  const lines=[];
  if(start)lines.push({coordinates:coordinates.slice(0,2),schematic:true});
  if(end>start)lines.push({coordinates:coordinates.slice(start,end+1),geometrySource:source,schematic:!mapped});
  if(end<coordinates.length-1)lines.push({coordinates:coordinates.slice(-2),schematic:true});
  const result={vehicle,coordinates,source,mapped,offsets,lines,
    networkStart:path.distances[start],networkEnd:path.distances[end],length:path.length};
  transferCache.set(leg,result);return result;
}
export function journeyActor(journey,minute,clamp=false){
  if(!journey)return null;
  const segments=journey.legs?.length?journey.legs:[journey],first=segments[0],last=segments.at(-1);
  if(!clamp&&(minute<first.startMinute||minute>=last.endMinute))return null;
  const segment=minute<first.startMinute?first:minute>=last.endMinute?last:
    segments.find(s=>s.startMinute<=minute&&minute<s.endMinute);
  if(!segment)return null; // No position can be inferred through an event gap.
  const mode=segment.mode,walkMode=journey.stepFree?'wheelchair':'walk';
  const veh=journey.followVehicle?segment:journey.vehicles?.find(v=>v.id===segment.vehicleId&&
    v.endMinute>segment.startMinute&&v.startMinute<segment.endMinute&&!/^empty/.test(v.role));
  let actor=sampleMovement(segment,minute,veh||segment);if(!actor)return null;
  let physicalMode=actor.waiting?walkMode:mode;
  const transfer=Math.min(segment.waitMinutes||0,segment.transferWalkMinutes||0);
  if(transfer>0&&veh&&actor.waiting){
    physicalMode=walkMode;
    const alignment=transferAlignment(segment,veh);
    if(minute<segment.startMinute+transfer){
      const f=(minute-segment.startMinute)/transfer,d=Math.max(0,f)*alignment.length;
      const offset=alignment.mapped&&(d<alignment.networkStart||d>alignment.networkEnd);
      const source=!alignment.mapped?'Modelled · schematic station access':offset?'Modelled · station-position connector':'Modelled · OSM pedestrian network';
      actor={...actor,...samplePath(alignment.coordinates,f),waiting:false,state:'station transfer',coordinatesPath:alignment.coordinates,
        geometrySource:alignment.source,transferEndpointOffsets:alignment.offsets,source,sourceType:source};
    }else actor={...actor,coordinates:veh.coordinates[0]};
  }
  if(clamp&&(minute<first.startMinute||minute>=last.endMinute)){
    actor={...actor,waiting:false,state:minute<first.startMinute?'before departure':journey.followVehicle?'movement complete':'arrived'};
  }
  return {...actor,occupancy:actor.occupancy??(actor.waiting||physicalMode!==mode?undefined:veh?.occupancy),
    legMode:mode,mode:physicalMode,id:journey.id,name:journey.name||journey.id,origin:journey.origin,destination:journey.destination,journeyId:journey.id};
}
