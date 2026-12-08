// Residents, journeys and transactions have different units. Only resident tours
// move population stock. Preserve the region's numerical resident control.
const PERIODS = ['am','pm','offpeak'];
const DAY = [.22,.24,.54];
const FORWARD = [.78,.5-.28*.22/.24,.5];
const PURPOSES = ['work','school','other'];
const DT = 5, N = 1440 / DT + 1;
const period = h => h>=7 && h<10 ? 0 : h>=16 && h<19 ? 1 : 2;
const normal = (x,mu,sigma) => Math.exp(-.5*((x-mu)/sigma)**2);
const clamp = (x,a,b) => Math.max(a,Math.min(b,x));
const blank = () => new Float64Array(N);
const sum = values => values.reduce((a,b)=>a+b,0);

function curve(evidence) {
  const values=Array(24).fill(0),seen=Array(24).fill(false);
  for (const entry of evidence?.hourly || []) {
    const h=entry[2],n=entry[3];
    if(Number.isInteger(h) && h>=0 && h<24 && n>0){values[h]+=n;seen[h]=true}
  }
  const ratios=values.map((value,h)=>{
    if(!seen[h])return 1;
    const peers=values.filter((_,k)=>seen[k] && period(k)===period(h));
    return clamp(value/(sum(peers)/peers.length),.15,3);
  });
  return {ratios,trips:sum(values),reportedHours:seen.filter(Boolean).length};
}

function residentTours(run,ids) {
  const n=ids.length, size=n*n, index=new Map(ids.map((z,i)=>[z,i]));
  const journeys=PERIODS.map(()=>new Float64Array(size)), durations=PERIODS.map(()=>new Float64Array(size));
  const rail=PERIODS.map(()=>new Float64Array(size)),externalByMode=new Map();
  for(const row of run.externalOD||[]){
    if(row.includedInRegionalOD===false)continue;
    const key=[row.period,row.entryZone,row.exitZone,row.mode].join('|');
    externalByMode.set(key,(externalByMode.get(key)||0)+Math.max(0,Number(row.journeys)||0));
  }
  let gateways=0;
  for(const row of run.od || []){
    const o=index.get(row.origin),d=index.get(row.destination),p=PERIODS.indexOf(row.period);
    if(o===undefined||d===undefined||p<0)continue;
    const k=o*n+d, gross=Math.max(0,Number(row.journeys)||0);
    const key=[row.period,row.origin,row.destination,row.mode].join('|'),external=externalByMode.get(key)||0;
    const removed=Math.min(gross,external),trips=gross-removed;
    externalByMode.set(key,external-removed);
    gateways+=removed;
    journeys[p][k]+=trips;durations[p][k]+=trips*(row.meanMinutes||0);
    if(['transit','bike_transit'].includes(row.mode))rail[p][k]+=trips;
  }
  const tours=new Float64Array(size);
  let error=0;
  for(let i=0;i<n;i++)for(let j=i;j<n;j++){
    const k=i*n+j,back=j*n+i;
    if(i===j){tours[k]=sum(journeys.map(v=>v[k]))/2;continue}
    // The regional assignment loads J_od,p=2*day_p*(f_p*T_od+(1-f_p)*T_do).
    // Recover both home→activity counts jointly, excluding gateway journeys.
    let aa=0,bb=0,ab=0,ay=0,by=0;
    for(let p=0;p<3;p++){
      const a=2*DAY[p]*FORWARD[p],b=2*DAY[p]*(1-FORWARD[p]);
      aa+=a*a+b*b;bb+=a*a+b*b;ab+=2*a*b;
      ay+=a*journeys[p][k]+b*journeys[p][back];by+=b*journeys[p][k]+a*journeys[p][back];
    }
    const determinant=aa*bb-ab*ab;
    let f=(ay*bb-by*ab)/determinant,r=(by*aa-ay*ab)/determinant;
    if(f<0){f=0;r=by/bb}else if(r<0){r=0;f=ay/aa}
    tours[k]=Math.max(0,f);tours[back]=Math.max(0,r);
    for(let p=0;p<3;p++){
      const a=2*DAY[p]*FORWARD[p],b=2*DAY[p]*(1-FORWARD[p]);
      error+=Math.abs(journeys[p][k]-a*f-b*r)+Math.abs(journeys[p][back]-b*f-a*r);
    }
  }
  const mean=durations.map((arr,p)=>arr.map((v,k)=>clamp(journeys[p][k]>0?v/journeys[p][k]:30,1,180)));
  const railShare=rail.map((arr,p)=>arr.map((v,k)=>journeys[p][k]>0?v/journeys[p][k]:0));
  return {tours,mean,railShare,gateways,reconciliationError:error};
}

function schedule(k,back,counts,rail,rate) {
  const cohorts=[];
  const work=.25/Math.max(1,rate),school=.25/Math.max(1,rate),mix=[work,school,1-work-school];
  for(let a=0;a<3;a++)for(let h=3;h<23;h++){
    const op=period(h),outMinutes=counts.mean[op][k];
    const depShape=a===0?normal(h+.5,7.8,1.6)+.13*normal(h+.5,14.2,2.4):
        a===1?normal(h+.5,7.45,1.1)+.21*normal(h+.5,12.75,1.45):
              .32*normal(h+.5,7.7,1.9)+normal(h+.5,12.6,3.15)+.55*normal(h+.5,17.4,2.0);
    for(let r=h+1;r<24;r++){
      const rp=period(r),backMinutes=counts.mean[rp][back],stay=(r-h)-outMinutes/60;
      if(stay<(.25+(a<2?1:0)))continue;
      const spread=Math.min(60,1440-r*60-backMinutes);
      if(spread<1)continue;
      const dwell=a===0?normal(stay,8.2,1.9)+.16*normal(stay,4.0,1.3):
          a===1?normal(stay,5.8,1.50)+.16*normal(stay,3.1,1.1):
                normal(stay,1.8,1.4)+.20*normal(stay,4,1.8);
      const proxy=(1+counts.railShare[op][k]*(rail.ratios[h]-1))*
                  (1+counts.railShare[rp][back]*(rail.ratios[r]-1));
      const w=depShape*dwell*proxy;
      if(w>1e-6)cohorts.push({a,op,rp,departure:h*60,arrival:h*60+outMinutes,
                               returnDeparture:r*60,returnArrival:r*60+backMinutes,spread,w});
    }
  }
  // Fit purpose and period marginals without independently inventing a return trip.
  // Every element in this distribution carries the same people through all four transitions.
  const targets=[mix,DAY.map((v,p)=>2*v*FORWARD[p]),DAY.map((v,p)=>2*v*(1-FORWARD[p]))];
  for(let pass=0;pass<18;pass++)for(const [i,key] of ['a','op','rp'].entries()){
    const totals=[0,0,0];
    for(const c of cohorts)totals[c[key]]+=c.w;
    const factors=totals.map((v,j)=>v?targets[i][j]/v:0);
    for(const c of cohorts)c.w*=factors[c[key]];
  }
  return cohorts;
}

// Add successive five-minute increments to the cumulative event curve. A cohort
// enters uniformly over its departure window, avoiding artificial on-the-hour jumps.
function ramp(series,start,span,people) {
  const first=Math.max(1,Math.floor(start/DT)+1),last=Math.min(N-1,Math.ceil((start+span)/DT));
  for(let i=first;i<=last;i++){
    const overlap=Math.min(i*DT,start+span)-Math.max((i-1)*DT,start);
    if(overlap>0)series[i]+=people*overlap/span;
  }
}
function integrate(series){for(let i=1;i<N;i++)series[i]+=series[i-1];return series}
function hourFlow(flow,start,span,key,purpose,weight) {
  for(let h=Math.floor(start/60);h<=Math.min(23,Math.floor((start+span)/60));h++){
    const share=Math.max(0,Math.min(60*(h+1),start+span)-Math.max(60*h,start))/span;
    if(!share)continue;
    flow[h][key][purpose]+=weight*share;
  }
}
const vector=()=>[0,0,0];
const flowBin=()=>({outD:vector(),outA:vector(),retD:vector(),retA:vector()});
function table(zone){
  return {id:zone.id,pop:zone.population,away:blank(),active:PURPOSES.map(blank),homeTravel:blank(),destTravel:PURPOSES.map(blank)};
}
function atSeries(series,minute){const k=Math.floor(minute/DT),f=minute/DT-k;return series[k]+f*(series[Math.min(N-1,k+1)]-series[k])}
function createModel(run,geo,railEvidence) {
  if(!run?.zones?.length||!geo?.cells?.length)throw new Error('Resident controls and geography are required');
  const zones=run.zones.map(table),ids=zones.map(v=>v.id),n=ids.length;
  const index=new Map(ids.map((id,i)=>[id,i])),byCell=new Map(geo.cells.map((c,i)=>[c.id,i]));
  const cellZone=geo.cells.map(c=>index.get(c.zone)), totals=zones.map(()=>[0,0,0,0]);
  for(const [i,c] of geo.cells.entries()){
    const z=cellZone[i];
    if(z===undefined)throw Error('Geography and run have different authority IDs');
    ['home',...PURPOSES].forEach((key,p)=>totals[z][p]+=c[key]);
  }
  if(totals.some(parts=>parts.some(v=>!(v>0))))throw new Error('Every run authority requires residential and activity allocation weights');
  const weights=geo.cells.map((c,i)=>['home',...PURPOSES].map((key,p)=>totals[cellZone[i]][p]?c[key]/totals[cellZone[i]][p]:0));
  const counts=residentTours(run,ids),rail=curve(railEvidence),buckets=[];
  const perHour=Array.from({length:n*n},()=>Array.from({length:24},flowBin));
  const tripRate=Math.max(.01,(run.provenance?.parameters?.tripsPerResident||2.15)/2);
  for(let o=0;o<n;o++)for(let d=0;d<n;d++){
    const k=o*n+d,num=counts.tours[k];
    if(!num)continue;
    const cohorts=schedule(k,d*n+o,counts,rail,tripRate);
    buckets.push({o,d,num,cohorts});
    for(const c of cohorts){
      ramp(zones[o].away,c.departure,c.spread,num*c.w);
      ramp(zones[o].away,c.returnArrival,c.spread,-num*c.w);
    }
  }
  const bounds=zones.map(z=>{integrate(z.away);const peak=Math.max(...z.away);return peak>z.pop?z.pop/peak:1});
  for(const [i,z] of zones.entries())for(let j=0;j<N;j++)z.away[j]*=bounds[i];
  let releasedTours=0;
  for(const {o,d,num,cohorts} of buckets){
    const od=perHour[o*n+d],reverse=perHour[d*n+o];releasedTours+=num*bounds[o];
    for(const c of cohorts){
      const w=num*bounds[o]*c.w;
      if(!w)continue;
      const {a,spread}=c;
      ramp(zones[d].active[a],c.arrival,spread,w);ramp(zones[d].active[a],c.returnDeparture,spread,-w);
      for(const series of [zones[o].homeTravel,zones[d].destTravel[a]]){
        ramp(series,c.departure,spread,w/2);ramp(series,c.arrival,spread,-w/2);
        ramp(series,c.returnDeparture,spread,w/2);ramp(series,c.returnArrival,spread,-w/2);
      }
      hourFlow(od,c.departure,spread,'outD',a,w);hourFlow(od,c.arrival,spread,'outA',a,w);
      hourFlow(reverse,c.returnDeparture,spread,'retD',a,w);hourFlow(reverse,c.returnArrival,spread,'retA',a,w);
    }
  }
  for(const z of zones)for(const series of [...z.active,z.homeTravel,...z.destTravel])integrate(series);
  const flows=Array.from({length:24},(_,h)=>perHour.map((f,k)=>{
    const hour=f[h],outbound=sum(hour.outD),returns=sum(hour.retD);
    return {origin:ids[Math.floor(k/n)],destination:ids[k%n],departures:outbound+returns,
            arrivals:sum(hour.outA)+sum(hour.retA),outbound,returns};
  }));
  const totalResidents=sum(zones.map(z=>z.pop));
  const diagnostics={allocatedTours:releasedTours,requestedTours:sum(counts.tours),excludedGatewayJourneys:counts.gateways,
    tourFitAbsoluteJourneyError:counts.reconciliationError,minimumResidentScale:Math.min(...bounds),
    komuterTimingTrips:rail.trips,komuterReportedHours:rail.reportedHours,stockIntervalMinutes:DT};
  let recent;
  function at(input=0){
    const minute=((Math.floor(Number(input)||0)%1440)+1440)%1440;
    if(recent?.minute===minute)return recent;
    const hour=Math.floor(minute/60),moves=flows[hour],cellValues=new Float64Array(geo.cells.length);
    const local=zones.map(z=>{
      const home=Math.max(0,z.pop-atSeries(z.away,minute)),activities=z.active.map(s=>Math.max(0,atSeries(s,minute)));
      const homeTravel=Math.max(0,atSeries(z.homeTravel,minute)),destinationTravel=z.destTravel.map(s=>Math.max(0,atSeries(s,minute)));
      const visitors=sum(activities),travelling=homeTravel+sum(destinationTravel);
      return {id:z.id,residentPopulation:z.pop,home,visitors,travelling,present:home+visitors+travelling,
        activities:Object.fromEntries(PURPOSES.map((a,i)=>[a,activities[i]])),arrivals:0,departures:0,
        homeTravel,destinationTravel};
    });
    for(const f of moves){local[index.get(f.origin)].departures+=f.departures;local[index.get(f.destination)].arrivals+=f.arrivals}
    for(let c=0;c<weights.length;c++){
      const z=local[cellZone[c]],w=weights[c];
      cellValues[c]=(z.home+z.homeTravel)*w[0];
      for(let j=0;j<3;j++)cellValues[c]+=(z.activities[PURPOSES[j]]+z.destinationTravel[j])*w[j+1];
    }
    recent={minute,hour,totalResidents,inTransit:sum(local.map(z=>z.travelling)),cells:cellValues,zones:local,flows:moves,diagnostics};
    return recent;
  }
  function detail(id,minute=0){
    const frame=at(minute),selection=new Map(),chosen=Array.isArray(id)?id:[id],selectedZones=new Set(chosen.filter(k=>index.has(k)));
    for(const key of new Set(chosen)){
      if(index.has(key)){selection.set(index.get(key),[1,1,1,1]);continue}
      const c=byCell.get(key);if(c===undefined||selectedZones.has(ids[cellZone[c]]))continue;
      const z=cellZone[c],v=selection.get(z)||[0,0,0,0];
      weights[c].forEach((w,j)=>v[j]+=w);selection.set(z,v);
    }
    const origins=new Map(),destinations=new Map();
    const residentDepartures = new Float64Array(n);
    const residentReturns = new Float64Array(n);
    let home=0,residentPopulation=0,visitors=0,travelling=0;
    for(const [i,w] of selection){
      const z=frame.zones[i];home+=z.home*w[0];residentPopulation+=z.residentPopulation*w[0];travelling+=z.homeTravel*w[0];
      PURPOSES.forEach((a,j)=>{visitors+=z.activities[a]*w[j+1];travelling+=z.destinationTravel[j]*w[j+1]});
      for(let j=0;j<n;j++){
        const incoming=perHour[j*n+i][frame.hour],outgoing=perHour[i*n+j][frame.hour];
        const leaveHome = sum(outgoing.outD) * w[0];
        const arriveHome = sum(incoming.retA) * w[0];
        residentDepartures[j] += leaveHome;
        residentReturns[j] += arriveHome;
        const arrivals=arriveHome+sum(incoming.outA.map((v,k)=>v*w[k+1]));
        const departures=leaveHome+sum(outgoing.retD.map((v,k)=>v*w[k+1]));
        origins.set(ids[j],(origins.get(ids[j])||0)+arrivals);
        destinations.set(ids[j],(destinations.get(ids[j])||0)+departures);
      }
    }
    const rank=map=>[...map].filter(([,people])=>people>.001).map(([zone,people])=>({id:zone,zone,people})).sort((a,b)=>b.people-a.people);
    const rankResidentAreas = counts => run.zones
      .map(({id,name},j) => ({id,name:name || id,count:counts[j]}))
      .sort((a,b) => b.count-a.count);
    const residentFlows = {outbound:rankResidentAreas(residentDepartures), returning:rankResidentAreas(residentReturns)};
    return {id,residentFlows,minute:frame.minute,hour:frame.hour,residentPopulation,home,visitors,travelling,present:home+visitors+travelling,
      arrivals:sum([...origins.values()]),departures:sum([...destinations.values()]),topOrigins:rank(origins),topDestinations:rank(destinations)};
  }
  return {at,detail,diagnostics};
}
export const preparePresence=createModel;
