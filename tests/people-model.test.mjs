import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { preparePresence } from '../src/people-model.js';

const root = fileURLToPath(new URL('../', import.meta.url));
const readJSON = path => JSON.parse(readFileSync(path, 'utf8'));
const geography = readJSON(root + 'public/data/people-geography.json');
const controls = readJSON(root + 'public/data/zones.json');
const sum = values => values.reduce((a,b) => a+b, 0);
const close = (a,b,tolerance=1e-6) => assert.ok(Math.abs(a-b)<=tolerance,`${a} differs from ${b}`);
const periods = ['am','pm','offpeak'];
const shares = [.22,.24,.54];
const forward = [.78,.5-.28*.22/.24,.5];

function toy({homeToSite=70,siteToHome=0,local=0,mode='car',minutes=30}={}) {
  const zones = [{id:'home',population:100},{id:'site',population:40}];
  const matrix = [[local,homeToSite],[siteToHome,0]];
  const cells = zones.flatMap(z => [
    {id:z.id+'/west',zone:z.id,home:1,work:0,school:0,other:0},
    {id:z.id+'/east',zone:z.id,home:0,work:1,school:1,other:1},
  ]);
  const od = [];
  for (let o=0;o<2;o++) for (let d=0;d<2;d++) periods.forEach((period,p)=>{
    const trips=2*shares[p]*(forward[p]*matrix[o][d]+(1-forward[p])*matrix[d][o]);
    od.push({period,origin:zones[o].id,destination:zones[d].id,mode,journeys:trips,meanMinutes:minutes});
  });
  return {run:{zones,od,externalOD:[]},geo:{cells}};
}
function baseline() {
  return JSON.parse(execFileSync(process.env.PYTHON || 'python3',
    ['-c','import json; from model import simulate; r=simulate(); print(json.dumps({k:r[k] for k in ("runId","od","zones","externalOD","provenance")}))'],
    {cwd:root,encoding:'utf8',maxBuffer:8_000_000}));
}

test('WorldPop cells reconcile each authority and allocate mapped activity opportunities',()=>{
  assert.equal(geography.grid.metres,1000);
  assert.equal(geography.cells.length,4191);
  assert.equal(new Set(geography.cells.map(c=>c.id)).size,geography.cells.length);
  assert.equal(sum(geography.cells.map(c=>c.home)),8932700);
  assert.ok(geography.sourceCounts.workFloorPolygons>80000);
  for(const z of controls){
    const cells=geography.cells.filter(c=>c.zone===z.id);
    assert.equal(sum(cells.map(c=>c.home)),z.population);
    for(const p of ['work','school','other'])close(sum(cells.map(c=>c[p])),1,1e-7);
    assert.ok(cells.some(c=>c.name));
    assert.ok(cells.some(c=>c.work>2*c.home/z.population));
    for(const c of cells){
      assert.equal(c.id,[z.id,c.x,c.y].join('/'));
      assert.ok(c.home>=0 && Number.isInteger(c.home));
      assert.ok(c.bbox[0]<=c.lon && c.lon<=c.bbox[2] && c.bbox[1]<=c.lat && c.lat<=c.bbox[3]);
      assert.ok(c.areaKm2>0 && c.areaKm2<=1);
    }
  }
});

test('a resident tour leaves home, spends time at its destination and returns in the other direction',()=>{
  const {run,geo}=toy();
  const m=preparePresence(run,geo);
  close(m.diagnostics.requestedTours,70);
  const am=m.at(480).flows.find(f=>f.origin==='home' && f.destination==='site');
  const morningReturn=m.at(480).flows.find(f=>f.origin==='site' && f.destination==='home');
  const evening=m.at(1020).flows.find(f=>f.origin==='site' && f.destination==='home');
  const eveningOut=m.at(1020).flows.find(f=>f.origin==='home' && f.destination==='site');
  assert.ok(am.outbound>morningReturn.returns);
  assert.ok(evening.returns>eveningOut.outbound);
  assert.ok(m.at(480).inTransit>0);
  assert.ok(m.detail('site/east',720).visitors>20);
  assert.equal(m.detail('site/east',0).present,0);
  assert.equal(m.detail('home/west',1440).present,100);
  const hourly=m.detail('site/east',480);
  assert.equal(hourly.topOrigins[0].id,'home');
  close(hourly.topOrigins[0].people,hourly.arrivals);
  assert.equal(m.detail('site/west',480).arrivals,0);
  close(m.detail(['site/east','site','site/east'],480).present,m.detail('site',480).present);
});

test('same-authority tours move from residential cells to activity cells and close locally',()=>{
  const {run,geo}=toy({homeToSite:0,local:100});
  const m=preparePresence(run,geo);
  assert.equal(m.at(0).cells[1],0);
  assert.ok(m.at(720).cells[1]>20);
  assert.ok(m.at(720).cells[0]<80);
  close(m.detail('home',720).present,100);
  close(m.detail(['home/east','home/west'],720).present,100);
  assert.equal(m.detail('home/east',720).topOrigins[0].id,'home');
  close(m.at(-1440).cells[0],100);
});

test('resident lists retain each paired activity, clock home arrivals, and add across home cells',()=>{
  const {run,geo}=toy({homeToSite:55,siteToHome:23,local:15,minutes:60});
  run.zones[0].name='Home district';
  run.zones[1].name='Site district';
  geo.cells[0].home=.75;
  geo.cells[1].home=.25;
  const m=preparePresence(run,geo);
  const total={outbound:{home:0,site:0},returning:{home:0,site:0}};
  for(let h=0;h<24;h++){
    const t=h*60, zone=m.detail('home',t), cell=m.detail('home/east',t);
    const combined=m.detail(['home/east','home/west','home/west'],t);
    const prior=m.at(t-60),current=m.at(t);
    const other=m.detail('site',t),both=m.detail(['site','home/east'],t);
    for(const kind of ['outbound','returning']){
      const full=zone.residentFlows[kind];
      assert.equal(full.length,2);
      assert.deepEqual(full.map(r=>r.id).sort(),['home','site']);
      assert.ok(full[0].count>=full[1].count);
      for(const r of full){
        assert.equal(r.name,run.zones.find(z=>z.id===r.id).name);
        total[kind][r.id]+=r.count;
        const countFrom=(d)=>d.residentFlows[kind].find(row=>row.id===r.id).count;
        close(countFrom(cell),.25*r.count);
        close(countFrom(combined),r.count);
        close(countFrom(both),countFrom(other)+countFrom(cell));
        // With a one-hour journey, each return reaches home in the next hour.
        const expected=kind==='outbound'
          ?current.flows.find(f=>f.origin==='home' && f.destination===r.id).outbound
          :prior.flows.find(f=>f.origin===r.id && f.destination==='home').returns;
        close(r.count,expected);
      }
    }
    const departures=sum(zone.residentFlows.outbound.map(r=>r.count));
    const arrivals=sum(zone.residentFlows.returning.map(r=>r.count));
    close(m.detail('home',t+60).home-zone.home,arrivals-departures);
    if(h===8)assert.ok(zone.arrivals>arrivals && zone.departures>departures);
  }
  for(const direction of Object.values(total)){
    close(direction.home,15);
    close(direction.site,55);
  }
});

test('imported counts are bounded by available residents and empty travel uses no phantom people',()=>{
  const {run,geo}=toy({homeToSite:5000,minutes:70});
  const m=preparePresence(run,geo);
  assert.ok(m.diagnostics.minimumResidentScale<.1);
  assert.ok(m.diagnostics.allocatedTours<m.diagnostics.requestedTours);
  for(let t=0;t<1440;t+=3){
    const f=m.at(t);
    close(sum(f.cells),140);
    assert.ok(f.zones[0].home>=0);
    assert.ok(f.zones[1].visitors+f.inTransit<=100+1e-8);
  }
  const empty=preparePresence({...run,od:[]},geo);
  close(empty.at(480).inTransit,0);
  close(empty.detail('home',480).present,100);
});

test('the rail clock influences rail-bearing tours, while daily-only rail counts carry no clock',()=>{
  const rail={hourly:[[0,1,7,100],[0,1,8,800],[0,1,9,100]]};
  const {run,geo}=toy({mode:'transit'});
  const plain=preparePresence(run,geo);
  const timed=preparePresence(run,geo,rail);
  assert.ok(timed.detail('home',480).departures>plain.detail('home',480).departures);
  close(timed.diagnostics.komuterTimingTrips,1000);
  assert.equal(timed.diagnostics.komuterReportedHours,3);
  const car=toy();
  close(preparePresence(car.run,car.geo,rail).at(485).inTransit,preparePresence(car.run,car.geo).at(485).inTransit);
  close(preparePresence(run,geo,{daily:[[0,1,2000]]}).at(485).inTransit,plain.at(485).inTransit);
});

test('all 1,440 minutes conserve the native regional baseline and hourly directions reconcile by scenario period',()=>{
  const run=baseline();
  const railPath=process.env.KV_PEOPLE_RAIL_JSON || root+'public/data/people-rail.json';
  const rail=existsSync(railPath)?readJSON(railPath):undefined;
  const m=preparePresence(run,geography,rail);
  close(m.diagnostics.requestedTours,9602652.5,.01);
  close(m.diagnostics.minimumResidentScale,1);
  assert.ok(m.diagnostics.tourFitAbsoluteJourneyError<.1);
  if(rail){
    assert.equal(m.diagnostics.komuterTimingTrips,19036);
    assert.equal(m.diagnostics.komuterReportedHours,23);
  }
  const byPeriod=periods.map(()=>new Map());
  let outward=0,returns=0,arrivals=0;
  const total=8932700;
  for(let t=0;t<1440;t++){
    const f=m.at(t);
    assert.equal(f.totalResidents,total);
    close(sum(f.cells),total);
    close(sum(f.zones.map(z=>z.home+z.visitors+z.travelling)),total);
    assert.ok(f.cells.every(v=>Number.isFinite(v) && v>=0));
    for(const z of f.zones)assert.ok(z.home>=0 && z.home<=z.residentPopulation+1e-7);
    if(t%60)continue;
    const h=f.hour,p=(h>=7 && h<10)?0:(h>=16 && h<19)?1:2;
    for(const area of f.zones){
      const detail=m.detail(area.id,t);
      assert.equal(detail.residentFlows.outbound.length,controls.length);
      const departures=sum(detail.residentFlows.outbound.map(r=>r.count));
      const arrivals=sum(detail.residentFlows.returning.map(r=>r.count));
      close(m.detail(area.id,t+60).home-detail.home,arrivals-departures,1e-5);
    }
    for(const flow of f.flows){
      const key=flow.origin+'|'+flow.destination;
      byPeriod[p].set(key,(byPeriod[p].get(key)||0)+flow.departures);
      outward+=flow.outbound;returns+=flow.returns;arrivals+=flow.arrivals;
    }
  }
  close(outward,m.diagnostics.allocatedTours,1e-5);
  close(returns,outward,1e-5);
  close(arrivals,2*outward,1e-5);
  for(const [p,period] of periods.entries()){
    const expected=new Map();
    for(const r of run.od.filter(r=>r.period===period)){
      const key=r.origin+'|'+r.destination;
      expected.set(key,(expected.get(key)||0)+r.journeys);
    }
    for(const r of run.externalOD.filter(r=>r.period===period)){
      const key=r.entryZone+'|'+r.exitZone;
      expected.set(key,expected.get(key)-r.journeys);
    }
    for(const [k,n] of expected)close(byPeriod[p].get(k),n,.1);
  }
  for(const z of m.at(1440).zones)close(z.home,z.residentPopulation);
  const kl=m.detail('kuala-lumpur',720);
  assert.ok(kl.present>kl.residentPopulation);
  close(sum(kl.topOrigins.map(r=>r.people)),kl.arrivals);
  close(sum(kl.topDestinations.map(r=>r.people)),kl.departures);
  const klCells=geography.cells.filter(c=>c.zone==='kuala-lumpur').map(c=>c.id);
  const merged=m.detail(klCells,720);
  for(const measure of ['home','visitors','travelling','present','arrivals','departures'])close(merged[measure],kl[measure]);
});
