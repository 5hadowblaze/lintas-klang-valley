// GPS timestamps can be epoch seconds, epoch milliseconds or ISO strings.
// In a feed outage, retain the last response for the same feed with its own
// observation times. Never animate between unobserved points.
export function epochSeconds(value) {
  if(value==null || value==='')return null;
  const number=Number(value);
  const sec=Number.isFinite(number)?(number>1e11?number/1000:number):Date.parse(value)/1000;
  return Number.isFinite(sec)&&sec>0?sec:null;
}
export function mergeObservations(cache,snapshots,now=Date.now()/1000,match=null){
  for(const item of snapshots||[]){
    const key=item.feed||'unknown',prev=cache.get(key);
    const rows=item.observations||[];
    if(!rows.length&&prev&&/outage|offline|stale|fail|error|unavailable/i.test(item.status||'')){
      cache.set(key,{...prev,status:item.status,receivedAt:now});continue;
    }
    const accepted=new Map(),previousRows=new Map((prev?.rows||[]).map(r=>[r.id,r]));
    for(const row of rows){
      const lon=Number(row.lon),lat=Number(row.lat);
      if(!Number.isFinite(lon)||!Number.isFinite(lat)||Math.abs(lat)>90||Math.abs(lon)>180)continue;
      const timestamp=epochSeconds(row.timestamp);
      const id=key+':'+row.id,previous=accepted.get(id)||previousRows.get(id);
      if(previous?.timestamp && timestamp && previous.timestamp>timestamp){accepted.set(id,previous);continue;}
      const fitted=match?.({...row,lon,lat})||{coordinates:[lon,lat],positionSource:'GPS as reported'};
      if(previous?.timestamp && timestamp && timestamp>previous.timestamp && timestamp-previous.timestamp<=60 &&
        Math.hypot((fitted.coordinates[0]-previous.coordinates[0])*111000,(fitted.coordinates[1]-previous.coordinates[1])*111000)<3){
        fitted.coordinates=previous.coordinates;fitted.positionSource+=' · sub-3 m stationary jitter suppressed';
      }
      accepted.set(id,{...row,id,name:row.routeId?row.routeId+' · '+row.id:row.id,
        mode:'bus',rawCoordinates:[lon,lat],...fitted,heading:Number.isFinite(+row.bearing)?+row.bearing*Math.PI/180:0,
        feed:key,timestamp,feedTimestamp:epochSeconds(item.feedTimestamp),reportedVehicleId:row.id});
    }
    // Do not roll a later snapshot backwards if requests complete out of order.
    const previous=epochSeconds(prev?.feedTimestamp),next=epochSeconds(item.feedTimestamp);
    if(previous&&next&&next<previous)continue;
    cache.set(key,{feed:key,status:item.status,feedTimestamp:item.feedTimestamp,receivedAt:now,rows:[...accepted.values()]});
  }
}
export function observationActors(cache,bounds,now=Date.now()/1000){
  const rows=[];
  for(const feed of cache.values())for(const a of feed.rows){
    if(!bounds.contains(a.coordinates))continue;
    const age=a.timestamp==null?null:now-a.timestamp;
    const stale=/outage|offline|stale|fail|error|unavailable/i.test(feed.status||'');
    const status=age==null?'GPS · time unknown':age< -30?'GPS · timestamp ahead':stale?'Stale GPS':age>86400?'Archived GPS':age>120?'Stale GPS':'Recent GPS';
    rows.push({...a,source:status,sourceType:status,status:feed.status,ageSeconds:age==null?null:Math.max(0,Math.floor(age)),
      isoTime:a.timestamp==null?null:new Date(a.timestamp*1000).toISOString(),receivedAt:feed.receivedAt,
      serviceId:a.routeId,vehicleId:a.reportedVehicleId});
  }
  return rows;
}

export function observationMatcher(routes) {
  const grid=new Map(),cell=.003;
  for(const r of routes.features){
    if(r.properties.mode!=='bus')continue;
    const co=r.geometry.coordinates,id=r.properties.routeId;
    for(let i=1;i<co.length;i++){
      const a=co[i-1],b=co[i];
      const pad=.0003;
      for(let x=Math.floor((Math.min(a[0],b[0])-pad)/cell);x<=Math.floor((Math.max(a[0],b[0])+pad)/cell);x++){
        for(let y=Math.floor((Math.min(a[1],b[1])-pad)/cell);y<=Math.floor((Math.max(a[1],b[1])+pad)/cell);y++){
          const key=id+'/'+x+'/'+y;if(!grid.has(key))grid.set(key,[]);grid.get(key).push([a,b]);
        }
      }
    }
  }
  return row=>{
    const lon=row.lon,lat=row.lat,candidates=grid.get(row.routeId+'/'+Math.floor(lon/cell)+'/'+Math.floor(lat/cell))||[];
    let best=30**2,point=null;
    const dxScale=Math.cos(lat*Math.PI/180)*111195;
    for(const [a,b] of candidates){
      const dx=(b[0]-a[0])*dxScale,dy=(b[1]-a[1])*111195;
      const sx=(lon-a[0])*dxScale,sy=(lat-a[1])*111195;
      if(Number.isFinite(row.bearing)&&row.speedMps>1.5&&Math.cos(Math.atan2(dx,dy)-row.bearing*Math.PI/180)<.5)continue;
      const t=Math.max(0,Math.min(1,(sx*dx+sy*dy)/(dx*dx+dy*dy||1)));
      const d=(t*dx-sx)**2+(t*dy-sy)**2;
      if(d<best){best=d;point=[a[0]+t*(b[0]-a[0]),a[1]+t*(b[1]-a[1])];}
    }
    return point?{coordinates:point,matchMetres:Math.sqrt(best),positionSource:'GPS matched to route shape within 30 m'}:
      {coordinates:[lon,lat],matchMetres:null,positionSource:'GPS as reported; no close direction-compatible route shape'};
  };
}
