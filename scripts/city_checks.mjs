// Run with Node 20+. Uses the prepared open-data snapshots, including real
// schedule offsets, shaped paths, OSM rail grades and archived GPS records.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import crypto from 'node:crypto';
import {measured,samplePath,prepareSchedules,scheduleActors,sampleMovement,journeyActor} from '../src/map/mobility.js';
import {mergeObservations,observationActors,observationMatcher} from '../src/map/observations.js';
import {compileQSim,qsimPosition} from '../src/map/qsim.js';
import {railIndex} from '../src/map/structures.js';

const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const manifest=read('public/city/manifest.json');
for(const [name,item] of Object.entries(manifest.assets)){
  const bytes=fs.readFileSync('public/city/'+name);
  assert.equal(bytes.length,item.bytes,name);
  assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),item.sha256,name);
}
const track=[[101.65,3.00],[101.65,3.001],[101.651,3.001]];
const projected=samplePath(track,.25,1.5);
assert(projected.coordinates[0]<101.65,'Northbound left-hand offset is west');
assert.equal(projected.heading,0);
assert(measured(track).length>220&&measured(track).length<224);
assert.deepEqual(samplePath(track,-1).coordinates,track[0]);
assert.deepEqual(samplePath(track,2).coordinates,track.at(-1));
assert.deepEqual(samplePath([track[0],track[0]],.5).coordinates,track[0]);
const leg={mode:'taxi',role:'passenger',coordinates:track,startMinute:480,endMinute:505,waitMinutes:5};
const waiting=journeyActor({id:'J',legs:[leg]},481);
assert(waiting.waiting);assert.equal(waiting.mode,'walk');assert.equal(waiting.id,'J');
assert.equal(journeyActor({id:'J',legs:[leg]},479),null);
const delivery={...leg,mode:'van',waitMinutes:0,loadingMinutes:5};
assert.equal(sampleMovement(delivery,503).state,'loading');
assert.deepEqual(sampleMovement(delivery,501).coordinates,sampleMovement(delivery,505).coordinates);
const schedule=read('public/data/service-patterns.json');
const routes=read('public/data/routes.geojson');
const shaped={...routes,features:routes.features.filter(f=>!/^Stop sequence schematic/i.test(f.properties.geometrySource||''))};
const stops=read('public/data/stations.geojson');
const patterns=prepareSchedules(schedule,shaped,stops);
const first=patterns.find(p=>p.mode==='rail'&&p.starts.length&&p.departures[1]>p.arrivals[1]);
assert(first,'Need a shaped rail pattern with real timed dwell');
const bounds={contains:()=>true},t0=first.starts[0];
const id=first.id+'@'+t0;
const position=t=>scheduleActors([first],(t0+t)/60,()=>true,bounds).find(x=>x.id===id).coordinates;
assert.deepEqual(position(first.arrivals[1]+.01),position(first.departures[1]-.01),'Train holds through exact station dwell');
assert.notDeepEqual(position(first.departures[1]+5),position(first.departures[1]-.01),'Train departs on its own schedule');
const grade=railIndex(read('public/city/structures.geojson'));
const structures=read('public/city/structures.geojson');
for(const type of ['tunnel','viaduct']){
  const way=structures.features.find(x=>x.properties.structure===type&&x.geometry.coordinates.length>2);
  const [a,b]=way.geometry.coordinates;
  assert.equal(grade([(a[0]+b[0])/2,(a[1]+b[1])/2],Math.atan2(b[0]-a[0],b[1]-a[1])).structure,type);
}
const feed=read('public/data/observed-bus.json');
const cache=new Map(),now=feed.observations[0].timestamp+15;
mergeObservations(cache,[feed],now,observationMatcher(shaped));
const current=observationActors(cache,bounds,now);
assert(current.some(a=>a.source==='Recent GPS'));
assert(current.every(a=>a.isoTime&&a.rawCoordinates&&(!a.matchMetres||a.matchMetres<=30)));
assert(observationActors(cache,bounds,now+3*86400).every(a=>a.source==='Archived GPS'));
mergeObservations(cache,[{feed:feed.feed,status:'offline',observations:[]}],now+200);
const stale=observationActors(cache,bounds,now+200);
assert.equal(stale.length,current.length);
assert.deepEqual(stale[0].coordinates,current[0].coordinates);
assert.equal(stale[0].isoTime,current[0].isoTime);
assert.equal(stale[0].source,'Stale GPS');
console.log(JSON.stringify({archiveHashes:Object.keys(manifest.assets).length,shapedTimetables:patterns.length,stationDwellSeconds:first.departures[1]-first.arrivals[1],gpsVehicles:current.length,within30m:current.filter(x=>x.matchMetres!==null).length,tests:'passed'},null,2));

const qsim=compileQSim({weight:2000,vehicleSegments:[{id:'trace',vehicleClass:'emptyTaxi',origin:'a',destination:'b',
  segments:[{linkId:'ab',startMinute:480,endMinute:482},{linkId:'ba',startMinute:484,endMinute:486}]}]},
  [{id:'ab',coordinates:track,geometrySource:'OSM directed'},{id:'ba',coordinates:track.slice().reverse(),geometrySource:'OSM directed'}])[0];
assert.equal(qsimPosition(qsim,479),null);
assert.equal(qsimPosition(qsim,483),null,'Do not fabricate locations through an event gap');
assert.equal(qsimPosition(qsim,486),null);
assert.equal(qsimPosition(qsim,481).role,'empty reposition');
assert.equal(qsimPosition(qsim,481).vehicleId,qsimPosition(qsim,485).vehicleId);
assert.equal(qsimPosition(qsim,485).linkId,'ba');

const {matchedKomuter}=await import('../src/map/komuter.js');
const komuter=read('public/city/komuter.json'), matched=matchedKomuter(routes,schedule,komuter);
assert.equal(matched.features.length,49);
const ktmSchedules=prepareSchedules(matched.services,{features:matched.features},stops);
assert.equal(ktmSchedules.length,49);
for(const span of komuter.patterns){
  const original=schedule[span.original], clipped=matched.services[span.id];
  assert.equal(clipped.stopIds.length,span.sections.length+1);
  assert.deepEqual(clipped.starts,original.starts.map(s=>s+original.departures[span.first]-original.departures[0]));
  for(let i=1;i<span.sections.length;i++)assert.deepEqual(komuter.sections[span.sections[i-1]].at(-1),komuter.sections[span.sections[i]][0]);
}
mergeObservations(cache,[{feed:feed.feed,status:'outage',observations:[]}],now+201);
assert.equal(observationActors(cache,bounds,now+201)[0].source,'Stale GPS');

const {stopReplay,stopReplayActor}=await import('../src/map/stop-replay.js');
const {attachTimings,vehiclePhases,transferAlignment}=await import('../src/map/mobility.js');
for(const [station,structure] of [['bus:1000165',null],['rkl:KJ20','viaduct'],['rkl:KJ10','tunnel']]){
  const ev=stopReplay(patterns,station,480),pattern=patterns.find(p=>p.id===ev.patternId);
  assert(ev.approachMinute<ev.arrivalMinute&&ev.arrivalMinute<ev.departureMinute);
  assert.equal(ev.serviceDate,'2026-12-09');
  const arrival=stopReplayActor(pattern,ev,ev.arrivalMinute+.0001);
  const departure=stopReplayActor(pattern,ev,ev.departureMinute-.0001);
  assert.equal(arrival.state,'boarding at stop');
  assert.deepEqual(arrival.coordinates,departure.coordinates);
  assert.notDeepEqual(stopReplayActor(pattern,ev,ev.approachMinute).coordinates,arrival.coordinates);
  assert.notDeepEqual(stopReplayActor(pattern,ev,ev.departureMinute+.15).coordinates,departure.coordinates);
  if(structure)assert.equal(grade(arrival.coordinates,arrival.heading).structure,structure);
  else {assert.equal(ev.modelledDwellSeconds,9);assert(measured([arrival.coordinates,ev.point]).length<12,'Bus must dock at Sheraton, not the later return leg of its loop');}
}
const transitVehicle={id:'train',mode:'rail',coordinates:track,startMinute:485,endMinute:500,occupancy:1};
const transfer={id:'traveller',legs:[{mode:'rail',role:'passenger',coordinates:[[101.6495,3],...track],startMinute:480,endMinute:500,
  waitMinutes:5,transferWalkMinutes:2,vehicleId:'train'}],vehicles:[transitVehicle]};
const walking=journeyActor(transfer,481),boardingWait=journeyActor(transfer,483),ride=journeyActor(transfer,486);
assert.equal(walking.state,'station transfer');assert.equal(walking.mode,'walk');
assert(walking.coordinates[0]>101.6495&&walking.coordinates[0]<101.65);
assert.deepEqual(boardingWait.coordinates,track[0]);assert.equal(boardingWait.waiting,true);
assert(Math.abs(ride.coordinates[0]-101.65)<1e-6);assert.equal(ride.occupancy,1);
const phases=vehiclePhases({id:'taxi',vehicles:[{id:'taxi',mode:'taxi',role:'empty approach',startMinute:480,endMinute:485,occupancy:0,coordinates:track},
  {id:'taxi',mode:'taxi',role:'occupied',startMinute:485,endMinute:495,occupancy:1,coordinates:track.slice().reverse()}]});
assert.equal(journeyActor(phases,485).occupancy,1);assert.equal(journeyActor(phases,496,true).state,'movement complete');

const mappedTransfer={...transfer,stepFree:true,legs:[{...transfer.legs[0],
  transferCoordinates:[[101.6495,3.0],[101.6495,3.0004],[101.64998,3.0004],[101.65,3.0]],
  transferGeometrySource:'OSM pedestrian network with station-position connectors',transferEndpointOffsets:{startMetres:0,endMetres:44.5}}]};
const routed=journeyActor(mappedTransfer,481);
assert.equal(routed.mode,'wheelchair');assert.equal(routed.geometrySource,mappedTransfer.legs[0].transferGeometrySource);
assert.deepEqual(routed.coordinates,samplePath(mappedTransfer.legs[0].transferCoordinates,.5).coordinates);
assert.equal(routed.source,'Modelled · OSM pedestrian network');
assert.equal(journeyActor(mappedTransfer,481.99).source,'Modelled · station-position connector');
assert.deepEqual(transferAlignment(mappedTransfer.legs[0],transitVehicle).lines.map(f=>f.schematic),[false,true]);
