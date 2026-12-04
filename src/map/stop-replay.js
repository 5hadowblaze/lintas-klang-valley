import {measured,scheduledFraction,samplePath} from './mobility.js';

// Published bus calls have zero dwell. In a kerb demonstration, reserve
// up to 12s of the preceding run for modelled boarding before the GTFS
// passage time. The following service retains its original clock.
export function stopReplay(patterns,stopId,minute,{mode}={}){
  let best=null,score=Infinity;
  for(const pattern of patterns){
    if(mode&&pattern.mode!==mode)continue;
    for(let i=1;i<pattern.stopIds.length-1;i++){
      if(pattern.stopIds[i]!==stopId)continue;
      const projected=samplePath(pattern.coords,pattern.offsets[i]);
      if(!projected||!Number.isFinite(pattern.offsets[i])||
        measured([projected.coordinates,pattern.stopCoordinates[i]]).length>(pattern.mode==='bus'?45:140))continue;
      if(pattern.offsets[i]<=pattern.offsets[i-1]||pattern.offsets[i]>=pattern.offsets[i+1])continue;
      for(const start of pattern.starts){
        const scheduledArrival=start+pattern.arrivals[i],publishedDeparture=start+pattern.departures[i];
        if(publishedDeparture<minute*60-1)continue;
        const rank=publishedDeparture-minute*60;
        if(rank>=score)continue;
        const added=pattern.mode==='bus'&&pattern.departures[i]===pattern.arrivals[i]?
          Math.min(12,(pattern.arrivals[i]-pattern.departures[i-1])/3):0;
        const arrival=scheduledArrival-added;
        const lead=Math.min(16,Math.max(1,(arrival-start-pattern.departures[i-1])*.7));
        const approach=arrival-lead;
        best={id:pattern.id+'@'+start,routeId:pattern.routeId,patternId:pattern.id,stopIndex:i,stopId,
          mode:pattern.mode,point:pattern.stopCoordinates[i],serviceDate:pattern.serviceDate,start,
          approachMinute:approach/60,arrivalMinute:arrival/60,departureMinute:publishedDeparture/60,
          modelledDwellSeconds:added,dwellBasis:added?'Modelled kerb dwell; published arrival equals departure':'Published GTFS stop times'};
        score=rank;
      }
    }
  }
  return best;
}
export function stopReplayActor(pattern,context,minute){
  const elapsed=minute*60-context.start;
  if(elapsed<0||elapsed>pattern.duration)return null;
  const i=context.stopIndex,arrival=context.arrivalMinute*60-context.start;
  const depart=pattern.departures[i],previous=pattern.departures[i-1];
  let t=elapsed;
  if(context.modelledDwellSeconds && elapsed>=previous && elapsed<arrival){
    t=previous+(elapsed-previous)*(pattern.arrivals[i]-previous)/(arrival-previous);
  }
  const waiting=elapsed>=arrival&&elapsed<=depart;
  const f=waiting?pattern.offsets[i]:scheduledFraction(pattern,t);
  const dock=pattern.mode==='bus'?Math.max(0,Math.min(1,(elapsed-arrival+12)/12,(depart+12-elapsed)/12)):0;
  const sample=samplePath(pattern.coords,f,pattern.mode==='bus'?1.35+dock*1.25:0);
  const state=waiting?'boarding at stop':elapsed<arrival?'approaching stop':elapsed<depart+18?'departing stop':'in service';
  const sourceType=(context.modelledDwellSeconds?'GTFS + modelled '+Number(context.modelledDwellSeconds.toFixed(1))+'s dwell':'Scheduled')+' · '+pattern.serviceDate;
  return {...sample,id:context.id,mode:pattern.mode,name:pattern.name,routeId:pattern.routeId,serviceDate:pattern.serviceDate,
    source:'Scheduled',sourceType,state,geometrySource:pattern.geometrySource,coordinatesPath:pattern.coords};
}
