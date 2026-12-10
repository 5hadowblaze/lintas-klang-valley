import './follow.css';
import maplibregl from 'maplibre-gl';
import booleanPointInPolygon from '@turf/boolean-point-in-polygon';
import {Protocol} from 'pmtiles';
import {sitePath} from '../paths.js';
import {registerPagesArchives} from './pages-archives.js';
import {drawStreet} from './street-drawing.js';
import {MapboxOverlay} from '@deck.gl/mapbox';
import {ArcLayer,ColumnLayer} from '@deck.gl/layers';
import {cityStyle,featureCollection as fc,lineFeature as line,pointFeature as point} from './style.js';
import {sharedScene} from './scene.js';
import {stopReplay,stopReplayActor} from './stop-replay.js';
import {matchedKomuter} from './komuter.js';
import {railIndex} from './structures.js';
import {createPeopleLayer} from './people-layer.js';
import {dynamicWindows} from './windows.js';
import {compileQSim,qsimPosition} from './qsim.js';
import {mergeObservations,observationActors,observationMatcher} from './observations.js';
import {palette,prepareSchedules,scheduleActors,scheduledVehicle,journeyActor,sampleMovement,samplePath,measured,attachTimings,vehiclePhases,transferAlignment} from './mobility.js';

const protocol=new Protocol();
maplibregl.addProtocol('pmtiles',protocol.tile);
const empty=()=>fc([]);
const memo=new Map();
async function json(asset,fallback){
  if(!memo.has(asset))memo.set(asset,fetch(sitePath(asset)).then(r=>{
    if(!r.ok)return fallback;
    return r.json();
  }).catch(()=>fallback));
  return memo.get(asset);
}
const layerGroups={
  rail:['tracks','rail-casing','rail-routes','viaducts'],bus:['bus-routes'],road:['roads-model'],
  stations:['network-stops','stop-labels'],buildings:['buildings'],vehicles:['fleet-points'],
  walking:['walking-links'],cycling:['cycling-links'],underground:['cutaway-tracks'],observations:['count-points'],boundary:['boundary-outline']
};
const isReduced=()=>window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const easeTime = ms=>isReduced()?0:ms;
const valid=p=>Array.isArray(p) && p.length>=2&&Number.isFinite(p[0])&&Number.isFinite(p[1]);
const normCenter=p=>Array.isArray(p)?p:[p?.lng??p?.lon,p?.lat];
const hash=str=>{let n=2166136261;for(const c of String(str))n=Math.imul(n^c.charCodeAt(0),16777619);return n>>>0;};
const stopMode=p=>String(p.mode||p.feed||'').toLowerCase().match(/bus|feeder/)?'bus':'rail';
function normalizeRoutes(data){
  return fc(data.features.filter(f=>f.geometry?.type==='LineString'&&f.geometry.coordinates.length>=2).map(f=>{
    const p=f.properties,mode=stopMode(p);
    return {...f,properties:{...p,mode,tint:/ktm|komuter/i.test(p.feed||p.name)?'#607e98':'#3f69ad'}};
  }));
}
const pickProps = raw => {
  const p={...raw};
  for(const key of ['routes','byClass','periods'])if(typeof p[key]==='string'){
    try { p[key]=JSON.parse(p[key]); } catch { /* preserve original text */ }
  }
  return p;
};
function regionalCamera(map){
  const height=map.getContainer().clientHeight,width=map.getContainer().clientWidth;
  // Fit the two-territory/six-district union, including the airport and port.
  // Regional terrain remains in view beyond its boundary.
  const zoom=Math.max(7,Math.min(9.7,Math.log2(Math.min(width/1.03,height/.98)*360/512)));
  return {center:[101.581,3.016],zoom,pitch:32,bearing:-13};
}
function boundsOf(coords){
  let x=Infinity,y=Infinity,xx=-Infinity,yy=-Infinity;
  for(const c of coords){x=Math.min(x,c[0]);y=Math.min(y,c[1]);xx=Math.max(xx,c[0]);yy=Math.max(yy,c[1]);}
  return [[x,y],[xx,yy]];
}
function modeVisible(mode,v){
  if(mode==='rail')return v.rail;
  if(mode==='bus')return v.bus;
  if(['walk','wheelchair'].includes(mode))return v.walking;
  if(['cycle','micromobility'].includes(mode))return v.cycling;
  return v.road;
}
function routeSample(run,period) {
  const result=[];
  for(const l of run?.links||[]){
    const metric=l.periods?.[period],coords=l.coordinates;
    if(!metric||!Array.isArray(coords)||coords.length<2||/schematic/i.test(l.geometrySource||''))continue;
    const bounds=boundsOf(coords),km=measured(coords).length/1000;
    if(km<.001)continue;
    const speed=Math.max(1,Number(metric.speedKph)||18);
    const interval=km/speed*60;
    const byClass=metric.byClass||{car:metric.vehiclesPerHour};
    for(const [c,v] of Object.entries(byClass)){
      if(v<=0)continue;
      // Sparse deterministic illustration, capped explicitly per link and class.
      const n=Math.min(4,Math.max(0,Math.round(v*interval/(60*50))));
      const mode=c==='emptyTaxi'?'taxi':c;
      const alignment=c==='emptyTaxi'&&l.origin===l.destination&&l.reverseCoordinates?.length?l.reverseCoordinates:coords;
      for(let i=0;i<n;i++)result.push({id:l.id+'/'+c+'/'+i,name:l.name,source:'Modelled · link interpolation',
        mode,p:l,coords:alignment,bounds:alignment===coords?bounds:boundsOf(alignment),interval,offset:((hash(l.id+c)%10000)/10000+i/n)%1,origin:l.origin,destination:l.destination,
        role:c==='emptyTaxi'?'empty reposition':'assigned link flow',weight:50,intervalVolume:v});
    }
  }
  return result;
}
const pairKey=(a,b)=>[a,b].map(p=>p[0].toFixed(5)+','+p[1].toFixed(5)).join('|');
function selectedLegLines(legs,weakSegments){
  const features=[];
  for(const leg of legs){
    const coords=leg.coordinates;if(!coords||coords.length<2)continue;
    const weak=leg.schematic===true||/schematic|approximate connector|estimated access|estimated egress|hypothetical/i.test((leg.geometrySource||'')+' '+(leg.source||''));
    let last=null,points=[];
    for(let i=1;i<coords.length;i++){
      const flag=weak||weakSegments.has(pairKey(coords[i-1],coords[i]));
      if(last!==flag){if(points.length)features.push(line(points,{schematic:last}));points=[coords[i-1]];last=flag;}
      points.push(coords[i]);
    }
    if(points.length)features.push(line(points,{schematic:last}));
  }
  return features;
}
const modeNames={walk:'Walking',wheelchair:'Wheelchair',cycle:'Cycling',motorcycle:'Motorcycle',rail:'Train',bus:'Bus',car:'Car',taxi:'Taxi',freight:'Freight',van:'Delivery van',lorry:'Lorry'};
function inspectionZoom(mode){
  if(mode==='rail')return 17.45;
  if(mode==='bus'||mode==='lorry')return 18.25;
  return ['walk','cycle','wheelchair','micromobility'].includes(mode)?19.45:18.5;
}
function actorAt(a,minute){
  const epoch=minute/a.interval+a.offset,cycle=Math.floor(epoch),f=epoch-cycle;
  return {...a,...samplePath(a.coords,f,1.3),id:a.id+'@'+cycle,startMinute:(cycle-a.offset)*a.interval,endMinute:(cycle+1-a.offset)*a.interval,coordinatesPath:a.coords};
}
function intersects(b,viewport){
  return b[0][0]<=viewport.getEast() && b[1][0]>=viewport.getWest() && b[0][1]<=viewport.getNorth() && b[1][1]>=viewport.getSouth();
}

export async function createCity(container,events={}){
  if(import.meta.env.VITE_PAGES==='true')await registerPagesArchives(protocol);
  const [buildingManifest,infra]=await Promise.all([json('/city/buildings.json',null),json('/city/infrastructure.json',null)]);
  const map=new maplibregl.Map({container,style:cityStyle(location.origin+sitePath('/').replace(/\/$/,''),!!buildingManifest,!!infra),
    center:[101.58,3.01],zoom:8.55,pitch:32,bearing:-13,minZoom:6.5,maxZoom:20,
    attributionControl:false,renderWorldCopies:false,canvasContextAttributes:{antialias:true},
    maxTileCacheSize:170,fadeDuration:100,keyboard:true,dragRotate:true,
    maxBounds:[[99.5,1.1],[103.9,5.1]],refreshExpiredTiles:false});
  map.addControl(new maplibregl.AttributionControl({compact:true}),'bottom-right');
  map.jumpTo(regionalCamera(map));
  let destroyed=false,minute=480,run=null,reference=null,period='am',observed=false;
  let lastRenderMs=0,totalRenderedFrames=0;
  const altitude={locked:false,driver:false,receiving:false,target:0,previousClamp:true};
  function groundElevation(center=map.getCenter()){
    const h=map.queryTerrainElevation(center);
    return Number.isFinite(h)?h:null;
  }
  function peerPose(c){
    const was=altitude.receiving;altitude.receiving=true;
    try{map.jumpTo(c);}finally{altitude.receiving=was;}
  }
  map.on('render',()=>{
    lastRenderMs=performance.now();totalRenderedFrames++;
    if(altitude.locked&&!map.isMoving()&&!map.isEasing()){
      if(altitude.driver){
        const h=groundElevation();
        // Zero is also the tile-loading fallback. Preserve the shared height
        // over a cold tile until MapLibre can distinguish it from sea level.
        if(h!==null&&(h!==0||map.areTilesLoaded()))altitude.target=h;
        if(Math.abs(altitude.target-map.getCenterElevation())>.015)map.setCenterElevation(altitude.target);
      }else if(Math.abs(altitude.target-map.getCenterElevation())>.015){
        peerPose({elevation:altitude.target});
      }
    }else if(!altitude.locked&&activeFollow&&!map.isEasing()&&lastRenderMs>followDelay&&map.getZoom()>14){
      const height=map.queryTerrainElevation(map.getCenter());
      if(Number.isFinite(height)&&Math.abs(height-map.getCenterElevation())>.6)map.setCenterElevation(height);
    }
  });
  let classifyGrade=()=>null,structureData=empty(),matchGPS=null,lastSnapshots=[];
  let activeFollow=null,followDelay=0,drawing=null,vertices=[],actors=[],schedules=[],traffic=[];
  let drawRevision=0,drawingPending=false,buildBoundary=[];
  let overlay,lastStamp=-Infinity,lastClock=-1,lastSource=-Infinity,routeFeatures=empty();
  let nativeVehicles=[],nativeById=new Map(),weakSegments=new Set(),tileWindow=null,windowActors=null,lastWindowCheck=-Infinity;
  let marker=null,tagTitle=null,tagNote=null,trackedForStats=null,trackingMode=null;
  let inspectionOpacity=1,probeAt=0,shieldUntil=0,autoZoom=0,viewOverride=false;
  let cameraTween=null,cameraFrame=0,writingCamera=false;
  function endCameraTween(){cameraTween=null;cancelAnimationFrame(cameraFrame);cameraFrame=0;}
  function moveCamera(pose){
    writingCamera=true;
    try{map.jumpTo(pose);}finally{writingCamera=false;}
  }
  function anchoredView(pose,duration=480,manual=true){
    const actor=trackedForStats;
    if(!activeFollow||!actor)return false;
    endCameraTween();map.stop();followDelay=0;
    if(manual)viewOverride=true;
    const start=camera(),target={zoom:pose.zoom??start.zoom,pitch:pose.pitch??start.pitch,bearing:pose.bearing??start.bearing};
    const bearingDelta=((target.bearing-start.bearing+540)%360)-180;
    const elapsed=easeTime(duration),begin=performance.now();
    cameraTween=target;
    function tick(t){
      if(!cameraTween||destroyed||!trackedForStats)return;
      const fraction=elapsed?Math.max(0,Math.min(1,(t-begin)/elapsed)):1;
      const k=fraction*fraction*(3-2*fraction),center=trackedForStats.coordinates;
      moveCamera({center,elevation:map.queryTerrainElevation(center)??map.getCenterElevation(),
        zoom:start.zoom+(target.zoom-start.zoom)*k,pitch:start.pitch+(target.pitch-start.pitch)*k,bearing:start.bearing+bearingDelta*k});
      if(fraction<1)cameraFrame=requestAnimationFrame(tick);else endCameraTween();
    }
    tick(begin);return true;
  }
  let prevBounds=null,visibleTraffic=[],selectedGeometry=null;
  const observationCache=new Map();
  const vis={rail:true,bus:false,road:true,stations:true,vehicles:true,walking:false,cycling:false,buildings:true,density:false,flows:false,underground:false};
  const choose = (name,data)=>map.getSource(name)?.setData(data);
  function metricLines(metrics=null){
    const links=(run?.links||[]).filter(l=>l.coordinates?.length>=2&&!/schematic/i.test(l.geometrySource||'')&&(!metrics||metrics.has(l.id)));
    choose('links',fc(links.map(l=>line(l.coordinates,{id:l.id,name:l.name,flow:(metrics?.get(l.id)||l.periods?.[period])?.vehiclesPerHour||0}))));
  }
  const windows=dynamicWindows(value=>{
    if(destroyed)return;
    if(value&&(value.runId!==run?.runId||value.period!==period||value.bucket!==Math.floor(minute/15)))return;
    tileWindow=value;windowActors=value?.native?compileQSim(value.native,run?.links||[]):null;
    metricLines(value?.metrics);updateActors(true);
  });
  function show(id,visible){if(map.getLayer(id))map.setLayoutProperty(id,'visibility',visible?'visible':'none');}
  function drawPreview(){
    const features=vertices.map((p,i)=>point(p,{vertex:i}));
    if(vertices.length>1)features.push(line(vertices));
    if(drawing==='polygon'&&vertices.length>2)features.push({type:'Feature',properties:{},geometry:{type:'Polygon',coordinates:[[...vertices,vertices[0]]]}});
    choose('drawing',fc(features));
  }
  function camera(){return {center:map.getCenter().toArray(),zoom:map.getZoom(),pitch:map.getPitch(),bearing:map.getBearing(),elevation:map.getCenterElevation()};}
  function paintOverlays(){
    if(observed||(!vis.density&&!vis.flows)){if(overlay){map.removeControl(overlay);overlay=null;}return;}
    if(!overlay){overlay=new MapboxOverlay({interleaved:true,layers:[]});map.addControl(overlay);}
    const layers=[],zones=run?.zones||[],zmap=new Map(zones.map(z=>[z.id,z]));
    if(vis.density&&zones.length){
      const growth=run.growth?.filter?.(r=>r.year===(run.scenario?.year||2025)&&r.case==='both'&&r.assumption==='central')||[];
      const byZone=new Map(growth.map(r=>[r.zone,r.residentsPerKm2]));
      const points=zones.map(z=>({...z,density:byZone.get(z.id)??(z.areaKm2?z.population/z.areaKm2:null)})).filter(z=>Number.isFinite(z.density));
      layers.push(new ColumnLayer({id:'density-columns',data:points,beforeId:'region-labels',diskResolution:12,radius:1250,extruded:true,
        getPosition:z=>[z.lon,z.lat],getElevation:z=>Math.min(z.density*.6,7400),getFillColor:z=>[62,111,100,Math.min(200,115+z.density/250)],
        getLineColor:[242,243,222,180],lineWidthUnits:'pixels',lineWidthMinPixels:1,stroked:true,pickable:false}));
    }
    if(vis.flows&&run?.od){
      const total=new Map();
      for(const d of run.od){
        if(d.period!==period||d.origin===d.destination||!zmap.has(d.origin)||!zmap.has(d.destination))continue;
        const key=d.origin+'|'+d.destination;total.set(key,(total.get(key)||0)+Number(d.journeys||d.trips||0));
      }
      const data=[...total].sort((a,b)=>b[1]-a[1]).slice(0,24).map(([key,n])=>{const [o,d]=key.split('|').map(k=>zmap.get(k));return {o:[o.lon,o.lat],d:[d.lon,d.lat],n};});
      layers.push(new ArcLayer({id:'od-arcs',beforeId:'region-labels',data,getSourcePosition:x=>x.o,getTargetPosition:x=>x.d,
        getSourceColor:[55,108,170,110],getTargetColor:[210,113,55,200],getWidth:x=>.9+3*Math.sqrt(x.n/(data[0]?.n||1)),
        greatCircle:false,getHeight:.19,widthUnits:'pixels',pickable:false}));
    }
    overlay.setProps({layers});
  }
  const vehicleObjects=()=>actors;
  function markFollow(actor){
    trackedForStats=actor;
    if(!actor){marker?.remove();marker=null;return;}
    if(!marker){
      const elem=document.createElement('div');elem.className='lintas-follow-marker';elem.setAttribute('role','img');
      const tag=document.createElement('span');tag.className='lintas-follow-tag';
      tagTitle=document.createElement('span');tagNote=document.createElement('small');
      tag.append(tagTitle,tagNote);elem.append(tag);
      marker=new maplibregl.Marker({element:elem,anchor:'center',opacityWhenCovered:1}).setLngLat(actor.coordinates).addTo(map);
    }else marker.setLngLat(actor.coordinates);
    marker.getElement().dataset.mode=actor.mode;
    const state=actor.waiting?'waiting for '+(modeNames[actor.legMode]||actor.legMode||'service').toLowerCase():actor.state||actor.role;
    const phase=state && state!=='in service'?' · '+state:'';
    const name=(modeNames[actor.mode]||actor.mode||'Traveller')+phase;
    const source=actor.sourceType||actor.source||'Modelled';
    const membership=Number.isFinite(actor.occupancy)?' · '+actor.occupancy+' aboard':'';
    const grade=actor.structure==='tunnel'?(vis.underground?' · tunnel cutaway':' · underground'):actor.structure==='viaduct'?' · elevated':'';
    const detail=source+membership+grade;
    const px=actor.elevation?actor.elevation*512*Math.pow(2,map.getZoom())/(40030228.884*Math.cos(actor.coordinates[1]*Math.PI/180)):0;
    marker.setOffset([0,-px*Math.sin(map.getPitch()*Math.PI/180)]);

    if(tagTitle.textContent!==name)tagTitle.textContent=name;
    if(tagNote.textContent!==detail)tagNote.textContent=detail;
    marker.getElement().setAttribute('aria-label',[name,detail,actor.id].join(', '));
  }
  function updateActors(force=false){
    if(destroyed||!map.getSource('fleet'))return;
    const stamp=performance.now();if(!force&&stamp-lastStamp<28)return;lastStamp=stamp;
    const bounds=map.getBounds();
    if(!observed&&(force||stamp-lastWindowCheck>260)){
      lastWindowCheck=stamp;windows.update(run,bounds,map.getZoom(),minute,period);
    }
    if(prevBounds===null){visibleTraffic=traffic.filter(a=>intersects(a.bounds,bounds));prevBounds=bounds;}
    const found=[];
    if(vis.vehicles && !observed){
      for(const e of run?.examples||[]){
        const a=journeyActor(e,minute);if(a&&(!a.vehicleId||a.waiting)&&modeVisible(a.mode,vis)&&bounds.contains(a.coordinates))found.push(a);
        for(const v of e.vehicles||[]){
          if(minute<v.startMinute||minute>=v.endMinute||!modeVisible(v.mode,vis))continue;
          const position=sampleMovement(v,minute);
          if(position&&bounds.contains(position.coordinates))found.push({...position,id:v.id,name:v.id,journeyId:e.id,origin:e.origin,destination:e.destination});
        }
      }
      for(const v of (windows.state()==='streamed'&&windowActors?windowActors:nativeVehicles)){if(!modeVisible(v.mode,vis))continue;const a=qsimPosition(v,minute);if(a&&bounds.contains(a.coordinates))found.push(a);}
      for(const t of visibleTraffic){if(!modeVisible(t.mode,vis))continue;const a=actorAt(t,minute);if(bounds.contains(a.coordinates))found.push(a);if(found.length>=190)break;}
    }
    if(vis.vehicles&&observed){
      if(vis.bus)found.push(...observationActors(observationCache,bounds));
    }else if(vis.vehicles){
      found.push(...scheduleActors(schedules,minute,m=>modeVisible(m,vis),bounds));
    }
    let tracked=null;
    if(activeFollow){
      if(activeFollow.stopReplay&&!observed)tracked=stopReplayActor(activeFollow.pattern,activeFollow.stopReplay,minute);
      else if(activeFollow.pickedPattern&&!observed)tracked=scheduledVehicle(activeFollow.pickedPattern,activeFollow.startMinute*60,minute);
      else if(observed&&activeFollow.reportedVehicleId)tracked=observationActors(observationCache,{contains:()=>true}).find(a=>a.id===activeFollow.id);
      else if(activeFollow.legs && !observed)tracked=journeyActor(activeFollow,minute,true);
      else if(nativeById.has(activeFollow.id))tracked=qsimPosition(nativeById.get(activeFollow.id),minute);
      else tracked=found.find(a=>a.id===activeFollow.id) || (activeFollow.interval?{...activeFollow,...samplePath(activeFollow.coords,Math.max(0,Math.min(1,(minute-activeFollow.startMinute)/activeFollow.interval)),1.3)}:null);
      if(tracked){
        const index=found.findIndex(a=>a.id===tracked.id);if(index<0)found.unshift(tracked);else found[index]=tracked;
        if(stamp>=followDelay&&!map.isEasing()&&minute!==lastClock){
          lastClock=minute;
          const target=tracked.coordinates,center=map.getCenter(),screen=map.project(target);
          const w=map.getContainer().clientWidth,h=map.getContainer().clientHeight;
          const screenError=Math.hypot(screen.x-w/2,screen.y-h/2);
          const mode=tracked.mode;
          if(trackingMode!==mode){
            trackingMode=mode;if(!viewOverride)autoZoom=inspectionZoom(mode);
          }
          if(stamp>probeAt&&vis.buildings&&map.getZoom()>15.2){
            probeAt=stamp+200;
            if(screen.x>=0&&screen.x<w&&screen.y>=0&&screen.y<h){
              const f=map.queryRenderedFeatures([[screen.x-4,screen.y-4],[screen.x+4,screen.y+4]],{layers:['buildings']});
              if(f.some(b=>Number(b.properties.height)>15))shieldUntil=stamp+750;
            }
            const opacity=vis.underground?.16:stamp<shieldUntil?.34:1;
            if(inspectionOpacity!==opacity){inspectionOpacity=opacity;map.setPaintProperty('buildings','fill-extrusion-opacity',opacity);}
          }
          // Limit lag in screen pixels at every speed. A spatial discontinuity
          // or high-speed frame always recentres immediately at the sample.
          const dx=target[0]-center.lng,dy=target[1]-center.lat;
          const blend=screenError>18?1:.68;
          const nextCenter=[center.lng+dx*blend,center.lat+dy*blend];
          const z=map.getZoom(),pitch=map.getPitch(),wantedPitch=stamp<shieldUntil?30:mode==='rail'?40:45;
          const nextZoom=viewOverride||cameraTween?z:z+Math.max(-.20,Math.min(.20,autoZoom-z));
          const nextPitch=viewOverride||cameraTween?pitch:pitch+Math.max(-2.5,Math.min(2.5,wantedPitch-pitch));
          const elevation=map.queryTerrainElevation(nextCenter)??map.getCenterElevation();
          if(Math.abs(dx)+Math.abs(dy)>1e-8||Math.abs(nextZoom-z)>.009||Math.abs(nextPitch-pitch)>.1||Math.abs(elevation-map.getCenterElevation())>.6)
            moveCamera({center:nextCenter,zoom:nextZoom,pitch:nextPitch,elevation});
        }
      }
    }
    function gradeVisible(a){
      if(a.mode!=='rail')return true;
      const grade=classifyGrade(a.coordinates,a.heading);
      a.structure=grade?.structure||'unclassified';a.trackWay=grade?.id;
      a.elevation=a.structure==='viaduct'?8:0;
      if(a.structure==='tunnel'&&map.getZoom()>13){
        a.depthMetres=-8;a.elevation=vis.underground?-8:0;a.verticalSource='Schematic depth · cutaway reveals vehicles below terrain';
        return vis.underground;
      }
      return true;
    }
    actors=found.filter(gradeVisible);
    if(activeFollow){if(tracked)gradeVisible(tracked);markFollow(tracked);}
    lastClock=minute;
    if(force || stamp-lastSource>120){
      lastSource=stamp;
      const points=(observed||map.getZoom()>=10.8) && map.getZoom()<16?actors.map(a=>point(a.coordinates,{id:a.id,tint:/Stale|Archived/.test(a.source)?'#867972':palette[a.mode]||palette.car})):[];
      choose('fleet',fc(points));
    }
    if(map.getZoom()>=14.8)map.triggerRepaint();
  }
  function compareTraffic(){
    const baselineLinks=new Map((reference?.links||[]).map(l=>[l.id,l]));
    const features=[];
    if(reference&&run)for(const l of run.links||[]){
      const b=baselineLinks.get(l.id)?.periods?.[period]?.vehiclesPerHour,v=l.periods?.[period]?.vehiclesPerHour;
      if(!Number.isFinite(b)||!Number.isFinite(v)||!l.coordinates?.length||/schematic/i.test(l.geometrySource||''))continue;
      features.push(line(l.coordinates,{id:l.id,name:l.name,baseline:b,scenario:v,delta:Number((v-b).toFixed(6))}));
    }
    choose('change-links',fc(features));
    show('traffic-difference',!!reference&&vis.road&&!observed);
    show('roads-model',!reference&&vis.road&&!observed);
  }
  function stopFollowing(){
    endCameraTween();activeFollow=null;trackingMode=null;viewOverride=false;shieldUntil=0;
    inspectionOpacity=vis.underground?.16:1;
    map.setPaintProperty('buildings','fill-extrusion-opacity',inspectionOpacity);
    markFollow(null);selectedGeometry=null;choose('selection',empty());
  }
  let ready=false;
  const loaded=new Promise((resolve,reject)=>{
    map.once('style.load',resolve);
    map.once('webglcontextlost',()=>{if(!ready)reject(new Error('WebGL context lost during map initialisation'));});
  });
  await loaded;ready=true;
  const sceneLayer=sharedScene(vehicleObjects,()=>vis,()=>structureData);
  map.addLayer(sceneLayer,'region-labels');
  const people=createPeopleLayer(map,events);

  map.on('move',()=>{
    prevBounds=null;
    if(altitude.receiving)return;
    if(altitude.locked){altitude.driver=true;altitude.target=map.getCenterElevation();}
    events.onCamera?.(camera());
  });
  map.on('moveend',()=>{prevBounds=null;if(!writingCamera)updateActors(true);});
  map.on('dragstart',()=>{if(activeFollow)stopFollowing();});
  map.on('click',e=>{
    const coords=e.lngLat.toArray();
    if(drawing && !buildBoundary.some(f=>booleanPointInPolygon(coords,f))){
      events.onDrawError?.('Choose a location inside the Klang Valley study boundary.');return;
    }
    if(drawing==='point'){events.onDraw?.({type:'Point',coordinates:coords});return;}
    if(drawing){if(!drawingPending){vertices.push(coords);drawRevision++;drawPreview();}return;}
    const xy=e.point;
    if(people.pick(xy,true))return;
    let matched=null,dist=13;
    for(const a of actors){const p=map.project(a.coordinates),d=Math.hypot(p.x-xy.x,p.y-xy.y);if(d<dist){matched=a;dist=d;}}
    if(matched){
      selectedGeometry=matched.coordinatesPath?line(matched.coordinatesPath):point(matched.coordinates);
      choose('selection',fc([selectedGeometry]));
      events.onPick?.({kind:'vehicle',id:matched.id,name:matched.name||matched.id,coordinates:matched.coordinates,properties:matched});return;
    }
    const box=[[xy.x-5,xy.y-5],[xy.x+5,xy.y+5]];
    const fs=map.queryRenderedFeatures(box,{layers:['network-stops','stop-labels','traffic-difference','roads-model','main-roads','minor-roads','rail-routes','bus-routes','zone-hit','region-labels','buildings']});
    const f=fs.find(f=>['network-stops','stop-labels'].includes(f.layer.id))||fs.find(f=>f.layer.id==='traffic-difference'||f.layer.id==='roads-model')||fs[0];
    if(!f)return;
    const id=f.layer.id,p=pickProps(f.properties);
    const kind=['network-stops','stop-labels'].includes(id)?'station':id==='zone-hit'?'zone':id==='region-labels'?'place':id==='buildings'?'building':id.endsWith('routes')?'route':'road';
    const pos=f.geometry.type==='Point'?f.geometry.coordinates:coords;
    if(kind==='building' && p.heightSource===undefined)p.heightSource=p.height?'source tag':'imputed';
    const geom=f.geometry.type==='LineString'?line(f.geometry.coordinates):point(pos);
    selectedGeometry=geom;choose('selection',fc([geom]));
    events.onPick?.({kind,id:p.id??f.id??p.name,name:p.name||p['name:en']||p.kind_detail||kind,coordinates:pos,properties:p});
  });
  map.on('mousemove',e=>{
    if(drawing)return;
    if(people.pick(e.point,false)){map.getCanvas().style.cursor='pointer';return;}
    const hits=map.queryRenderedFeatures(e.point,{layers:['network-stops','roads-model','rail-routes','zone-hit']});
    map.getCanvas().style.cursor=hits.length?'pointer':'';
  });
  const ro=new ResizeObserver(()=>{if(!destroyed)map.resize()});ro.observe(container);
  const feed=Promise.all([json('/data/routes.geojson',empty()),json('/data/stations.geojson',empty()),json('/data/boundary.geojson',empty()),json('/data/service-patterns.json',{}),json('/city/structures.geojson',empty()),json('/city/komuter.json',{}),json('/city/airport-rail.geojson',empty())])
    .then(([r,st,boundary,patterns,structures,komuter,airport])=>{
      if(destroyed)return;
      buildBoundary=boundary.features;
      structureData=structures;choose('structures',structures);classifyGrade=railIndex(structures);
      routeFeatures=normalizeRoutes(r);const stops=fc(st.features.map(f=>({...f,properties:{...f.properties,mode:stopMode(f.properties)}})));
      const ktm=matchedKomuter(routeFeatures,patterns,komuter);
      const shaped=fc([...routeFeatures.features.filter(f=>!/^Stop sequence schematic/i.test(f.properties.geometrySource||'')),
        ...ktm.features,...normalizeRoutes(airport).features]);
      choose('routes',shaped);choose('stops',stops);choose('boundary',boundary);
      matchGPS=observationMatcher(shaped);if(lastSnapshots.length)mergeObservations(observationCache,lastSnapshots,Date.now()/1000,matchGPS);
      schedules=prepareSchedules({...patterns,...ktm.services},shaped,stops);for(const j of run?.examples||[])attachTimings(j,schedules);updateActors(true);
    });
  const api={
    setTime(value){if(Number.isFinite(value)){const jumped=Math.abs(value-minute)>.5;minute=value;people.setTime(value);updateActors(jumped);}},
    setRun(next,p='am'){
      run=next;period=p;people.setRun(next);for(const j of run?.examples||[])attachTimings(j,schedules);windows.invalidate();tileWindow=null;windowActors=null;
      weakSegments=new Set();
      for(const l of run?.links||[])if(/schematic/i.test(l.geometrySource||''))for(let i=1;i<l.coordinates.length;i++)weakSegments.add(pairKey(l.coordinates[i-1],l.coordinates[i]));
      const product=run?.engineProducts?.matsim;
      nativeVehicles=compileQSim(product,run?.links||[]);nativeById=new Map(nativeVehicles.map(v=>[v.id,v]));
      traffic=product?.vehicleSegments?.length?[]:routeSample(run,p);prevBounds=null;
      metricLines();
      choose('zones',fc((run?.zones||[]).filter(z=>valid([z.lon,z.lat])).map(z=>point([z.lon,z.lat],{id:z.id,name:z.name}))));
      map.setPaintProperty('roads-model','line-width',['interpolate',['linear'],['sqrt',['max',0,['get','flow']]],0,.45,32,1.15,100,2.1,300,4.5]);
      if(!drawing)choose('drawing',fc((run?.scenario?.edits||[]).filter(e=>e.geometry).map(e=>({type:'Feature',properties:{edit:e.type},geometry:e.geometry}))));
      compareTraffic();paintOverlays();updateActors(true);
    },
    setPeopleMode(mode){if(mode)stopFollowing();people.setMode(mode);},
    setPeopleSelection(id){return people.setSelection(id);},
    peopleDetail(id){return people.detail(id);},
    peopleOptions(){return people.options();},
    peopleStatus(options){return people.status(options);},
    setReference(baseline){reference=baseline;compareTraffic();},
    setObserved(value){observed=!!value;stopFollowing();compareTraffic();paintOverlays();updateActors(true);},
    setObservations(snapshots,options={}){if(options.replace)observationCache.clear();lastSnapshots=snapshots;mergeObservations(observationCache,snapshots,Date.now()/1000,matchGPS);if(observed)updateActors(true);},
    setLayer(id,visible){
      vis[id]=!!visible;
      for(const l of layerGroups[id]||[])show(l,visible&&!(id==='road'&&observed));
      if(id==='road'){show('roads-model',visible&&!observed&&!reference);show('traffic-difference',visible&&!observed&&!!reference);}
      if(id==='bus'||id==='rail'||id==='stations'){
        const enabled=[...(vis.rail?['rail']:[]),...(vis.bus?['bus']:[])];
        const filter=['in',['get','mode'],['literal',enabled]];
        for(const layer of ['network-stops','stop-labels'])map.setFilter(layer,filter);
      }
      if(id==='underground'){inspectionOpacity=visible?.16:1;map.setPaintProperty('buildings','fill-extrusion-opacity',inspectionOpacity);}
      if(id==='density'||id==='flows')paintOverlays();
      updateActors(true);
    },
    getCamera:camera,
    movements(){return actors.map(a=>({id:a.id,coordinates:a.coordinates,heading:a.heading,source:a.source,mode:a.mode,vehicleId:a.vehicleId,role:a.role,structure:a.structure,state:a.state,isoTime:a.isoTime,serviceDate:a.serviceDate}));},
    groundElevation(center){return groundElevation(center);},
    setElevationLock(enabled,elevation,driver=false){
      if(!enabled){
        if(altitude.locked){
          altitude.locked=false;altitude.driver=false;
          map.setCenterClampedToGround(altitude.previousClamp);
          const current=groundElevation();if(altitude.previousClamp&&current!==null)peerPose({elevation:current});
        }
        return;
      }
      if(!altitude.locked)altitude.previousClamp=map.getCenterClampedToGround();
      altitude.locked=true;altitude.driver=!!driver;
      altitude.target=Number.isFinite(elevation)?elevation:map.getCenterElevation();
      map.setCenterClampedToGround(false);peerPose({elevation:altitude.target});map.triggerRepaint();
    },
    setCamera(c,options={}){
      if(!c)return;
      if(options.peer&&altitude.locked){
        altitude.driver=false;
        if(Number.isFinite(c.elevation))altitude.target=c.elevation;
        peerPose({...c,elevation:altitude.target});return;
      }
      const center=normCenter(c.center??c),current=map.getCenter();
      if(activeFollow&&valid(center)&&Math.abs(center[0]-current.lng)+Math.abs(center[1]-current.lat)<1e-7&&
        Number.isFinite(c.pitch)&&Math.abs(c.pitch-map.getPitch())>.2&&anchoredView(c))return;
      map.jumpTo({...c,...(valid(center)?{center}:{})});
    },
    flyTo(center,zoom=15){stopFollowing();map.flyTo({center:normCenter(center),zoom,pitch:zoom>13?55:38,duration:easeTime(1450),essential:false});},
    reset(){stopFollowing();map.easeTo({...regionalCamera(map),duration:easeTime(1050)});},
    topDown(){if(!anchoredView({pitch:0,bearing:0},580))map.easeTo({pitch:0,bearing:0,duration:easeTime(580)});},
    zoomBy(amount){const zoom=map.getZoom()+amount;if(!anchoredView({zoom},350))map.easeTo({zoom,duration:easeTime(350)});},
    orbit(){const target={bearing:map.getBearing()+42,pitch:Math.max(38,map.getPitch())};if(!anchoredView(target,700))map.easeTo({...target,duration:easeTime(1000)});},
    setDrawing(mode){drawRevision++;drawingPending=false;drawing=mode;vertices=[];map.getCanvas().style.cursor=mode?'crosshair':'';if(mode){stopFollowing();map.doubleClickZoom.disable();}else map.doubleClickZoom.enable();drawPreview();},
    finishDrawing(){
      if(!drawing||vertices.length<(drawing==='polygon'?3:2))return null;
      if(vertices.some((p,i)=>i&&p[0]===vertices[i-1][0]&&p[1]===vertices[i-1][1]))return null;
      if(drawing==='street'){
        if(drawingPending)return null;
        drawingPending=true;const rev=++drawRevision;const waypoints=vertices.map(p=>p.slice());
        return drawStreet(waypoints)
          .then(g=>{
            if(rev!==drawRevision||destroyed)return null;
            drawingPending=false;drawing=null;map.doubleClickZoom.enable();map.getCanvas().style.cursor='';
            choose('drawing',fc([line(g.coordinates)]));events.onDraw?.(g);return g;
          }).catch(e=>{if(rev===drawRevision&&!destroyed){drawingPending=false;events.onDrawError?.(e.message);}return null;});
      }
      const geometry=drawing==='polygon'?{type:'Polygon',coordinates:[[...vertices,vertices[0]]]}:{type:'LineString',coordinates:[...vertices]};
      drawing=null;map.doubleClickZoom.enable();map.getCanvas().style.cursor='';events.onDraw?.(geometry);return geometry;
    },
    stopReplay(id,at=minute,options={}){return stopReplay(schedules,id,at,options);},
    followStopReplay(context){
      if(!context)return;
      const pattern=schedules.find(p=>p.id===context.patternId);
      if(!pattern)return;
      const a=stopReplayActor(pattern,context,minute);if(!a)return;
      api.follow({...a,stopReplay:context,pattern});updateActors(true);
    },
    follow(item){
      const previous=activeFollow;stopFollowing();if(!item)return;
      if(item.legs)attachTimings(item,schedules);
      activeFollow=item.legs?vehiclePhases(item):item.stopReplay?item:actors.find(a=>a.id===item.id)||item.properties||item;
      if(!activeFollow.legs&&!activeFollow.stopReplay&&!observed){
        const j=run?.examples?.find(j=>j.id===activeFollow.id||j.vehicles?.some(v=>v.id===activeFollow.id));
        if(j)activeFollow=j.id===activeFollow.id?j:vehiclePhases({...j,id:activeFollow.id});
        else if(activeFollow.source==='Scheduled'){
          const split=String(activeFollow.id).lastIndexOf('@'),id=String(activeFollow.id).slice(0,split);
          const start=Number(String(activeFollow.id).slice(split+1)),pattern=schedules.find(p=>p.id===id);
          if(pattern&&pattern.starts.includes(start))activeFollow={...activeFollow,pickedPattern:pattern,startMinute:start/60};
        }
      }
      const a=activeFollow.legs?journeyActor(activeFollow,minute,true):activeFollow;
      const coordinates=a?.coordinates;if(!valid(coordinates))return;
      const legs=activeFollow.legs?.flatMap(l=>{
        const vehicle=activeFollow.vehicles?.find(v=>v.id===l.vehicleId&&v.mode==='rail');
        if(!l.transferWalkMinutes||!vehicle?.coordinates?.length)return [l];
        return [...transferAlignment(l,vehicle).lines,{...l,coordinates:vehicle.coordinates}];
      })||[{coordinates:a.coordinatesPath,geometrySource:a.geometrySource}];
      choose('selection',fc(selectedLegLines(legs,weakSegments)));markFollow(a);
      const current=map.getCenter(),km=maplibregl.LngLat.convert(coordinates).distanceTo(current)/1000;
      trackingMode=a.mode;autoZoom=inspectionZoom(trackingMode);
      const zoom=autoZoom,pitch=trackingMode==='rail'?40:45;
      const detailed=map.getZoom()>=13.8;
      map.stop();followDelay=0;
      if(previous||detailed){
        moveCamera({center:coordinates,elevation:map.queryTerrainElevation(coordinates)??0,zoom:km>.12?zoom:map.getZoom(),pitch:km>.12?pitch:map.getPitch()});
        if(km<=.12)anchoredView({zoom,pitch},300,false);
      }else{
        moveCamera({center:coordinates,elevation:map.queryTerrainElevation(coordinates)??0,zoom:Math.min(zoom,Math.max(14,map.getZoom())),pitch:map.getPitch()});
        anchoredView({zoom,pitch},600,false);
      }
      updateActors(true);
    },
    resize(){map.resize();},
    project(coordinates){const p=map.project(coordinates);return [p.x,p.y];},
    legend(){return {vehicleSample:nativeVehicles.length?'Sampled MATSim link events (1:2,000) plus individual model itineraries and weekday schedules. Within-link positions interpolated.':'Road movements sampled by assigned link, up to 4 per class; individual trip examples and weekday schedules shown separately.',height:'Metres above ground. Unreported building heights use 7.5 m; floor counts use 3.1 m per floor.',rail:'Rapid KL uses publisher GTFS shapes. Komuter follows matched OSM track only on connected stop pairs; platform and parallel track inferred. Airport rail uses inferred OSM track. Other unshaped services retain station inventory.',traffic:'Orange corridor width increases with modelled vehicles per hour.',delta:'Scenario minus baseline (vehicles/hour). Teal decreases, rust increases, grey zero. Width increases at 10, 100 and 1,000 veh/h.',physical:'Road geometry follows directed centrelines, with 1.3–1.5 m schematic left offsets. Bridge/tunnel grade is OSM-tag proximity with schematic ±8 m. Vehicle locations on MATSim links and between GTFS stops are interpolated.',relief:'Mapterhorn DEM terrain with hillshade. Ground height falls back to zero when a tile is missing.'};},
    stats(){
      const el=map.getContainer(),actor=trackedForStats,p=actor?map.project(actor.coordinates):null;
      const centerPixel=map.project(map.getCenter()),offset=marker?.getOffset(),screen=p?[p.x+(offset?.x||0),p.y+(offset?.y||0)]:null;
      return {people:people.status(),followed:actor?{id:actor.id,mode:actor.mode,phase:actor.state||actor.role,coordinates:actor.coordinates,
        screen,projectedCenter:[centerPixel.x,centerPixel.y],viewport:[el.clientWidth,el.clientHeight],
        safeFrame:screen[0]>=32&&screen[0]<=el.clientWidth-32&&screen[1]>=74&&screen[1]<=el.clientHeight-32,
        source:actor.sourceType||actor.source,structure:actor.structure||null}:null,elevationLock:altitude.locked?{driver:altitude.driver,target:altitude.target}:null,centerElevation:map.getCenterElevation(),groundAtCenter:map.queryTerrainElevation(map.getCenter()),lastRenderMs,totalRenderedFrames,glbAssets:{...sceneLayer.assets},windowStatus:windows.state(),dynamicTileCount:tileWindow?.tiles||0,comparisonReference:reference?.runId||null,loadedTiles:Object.values(map.style.sourceCaches||{}).reduce((n,s)=>n+Object.keys(s._tiles||{}).length,0),qsimTraces:nativeVehicles.length,activeActors:actors.length,displayedVehicles:(observed||map.getZoom()>=10.8)?actors.length:0,observedVehicles:observed?actors.length:0,hasBuildings:!!buildingManifest,scheduledPatterns:schedules.length,renderSources:['MapLibre','Three.js','deck.gl']};},
    destroy(){destroyed=true;people.destroy();endCameraTween();windows.destroy();markFollow(null);ro.disconnect();map.remove();},
    ready:feed
  };
  return api;
}
