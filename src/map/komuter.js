// Each fragment's service clock starts at its first retained GTFS departure.
// The endpoints of adjacent sections are the same projected station anchor.
export function matchedKomuter(canonical,patterns,matched){
  const byId=new Map(canonical.features.map(f=>[f.properties.id,f]));
  const features=[],services={};
  for(const span of matched?.patterns||[]){
    const route=byId.get(span.original),p=patterns[span.original];
    if(!p||!route)continue;
    const coords=[];
    for(const key of span.sections){
      const part=matched.sections[key];
      if(!part?.length)continue;
      coords.push(...(coords.length?part.slice(1):part));
    }
    if(coords.length<2)continue;
    const first=span.first,stop=span.last+1,shift=p.departures[first]-p.departures[0];
    const geometrySource='OSM rail matched to KTMB stops; parallel track and platform inferred';
    features.push({type:'Feature',geometry:{type:'LineString',coordinates:coords},properties:{
      ...route.properties,id:span.id,originalPattern:span.original,geometrySource}});
    services[span.id]={...p,geometrySource,stopIds:p.stopIds.slice(first,stop),
      arrivals:p.arrivals.slice(first,stop),departures:p.departures.slice(first,stop),
      starts:(p.starts||[]).map(t=>t+shift),
      frequencies:(p.frequencies||[]).map(f=>({...f,start:f.start+shift,end:f.end+shift}))};
  }
  return {features,services};
}
