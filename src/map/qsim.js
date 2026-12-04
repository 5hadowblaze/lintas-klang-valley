import {samplePath} from './mobility.js';

export function compileQSim(product,links) {
  const inventory=new Map(links.map(l=>[l.id,l]));
  return (product?.vehicleSegments||[]).map(v=>({
    id:v.id,mode:v.vehicleClass==='emptyTaxi'?'taxi':v.vehicleClass,vehicleClass:v.vehicleClass,
    origin:v.origin,destination:v.destination,role:v.vehicleClass==='emptyTaxi'?'empty reposition':'assigned vehicle',
    source:'MATSim QSim · interpolated link position',name:v.vehicleClass+' · '+v.id,weight:product.weight,
    segments:v.segments.map(s=>{
      const link=inventory.get(s.linkId);
      if(!link||!link.coordinates?.length||/schematic/i.test(link.geometrySource||'')||s.endMinute<=s.startMinute)return null;
      const coordinates=v.vehicleClass==='emptyTaxi'&&link.origin===link.destination&&link.reverseCoordinates?.length?link.reverseCoordinates:link.coordinates;
      return {...s,coordinates,geometrySource:link.geometrySource};
    }).filter(Boolean)
  })).filter(v=>v.segments.length);
}
export function qsimPosition(v,minute){
  const segment=v.segments.find(s=>s.startMinute<=minute&&minute<s.endMinute);
  if(!segment)return null;
  const t=(minute-segment.startMinute)/(segment.endMinute-segment.startMinute);
  const pos=samplePath(segment.coordinates,t,1.3);
  if(!pos)return null;
  return {id:v.id,name:v.name,vehicleId:v.id,origin:v.origin,destination:v.destination,mode:v.mode,
    role:v.role,source:v.source,sourceType:v.source,weight:v.weight,linkId:segment.linkId,
    startMinute:segment.startMinute,endMinute:segment.endMinute,coordinatesPath:segment.coordinates,
    geometrySource:segment.geometrySource,...pos};
}
