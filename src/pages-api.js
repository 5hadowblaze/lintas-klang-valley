// GitHub Pages serves the prepared studies. Custom regional computations run in a web worker.
import { sitePath } from './paths.js';
import { callPagesModel } from './pages_model_client.js';

const runs = new Map();
const files = new Map();
const data = name => read('/pages-data/' + name + '.json');
function read(path) {
  if (!files.has(path)) {
    files.set(path, fetch(sitePath(path)).then(response => {
      if (!response.ok) throw Error('Could not load ' + path.split('/').pop() + '. Refresh to retry.');
      return response.json();
    }).catch(error => { files.delete(path); throw error; }));
  }
  return files.get(path);
}
function remember(run) {
  runs.set(run.runId, run);
  return run;
}
async function baseline() { return remember(await data('baseline')); }
async function byId(id) {
  if (!runs.has(id)) {
    const base = await baseline();
    if (base.runId !== id) remember(await data('kajang'));
  }
  const run = runs.get(id);
  if (!run) throw Error('Reopen the saved scenario to calculate this run on this device.');
  return run;
}
let database;
async function evidenceStore(action, arg) {
  database ??= new Promise((resolve, reject) => {
    const opening = indexedDB.open('lintas-evidence-v1', 1);
    opening.onupgradeneeded = () => opening.result.createObjectStore('datasets', {keyPath:'id'});
    opening.onsuccess = () => resolve(opening.result);
    opening.onerror = () => reject(opening.error);
  });
  const db = await database;
  return new Promise((resolve, reject) => {
    const transaction = db.transaction('datasets', action === 'get' ? 'readonly' : 'readwrite');
    const request = transaction.objectStore('datasets')[action](arg);
    transaction.oncomplete = () => resolve(request.result);
    transaction.onabort = () => reject(transaction.error);
    transaction.onerror = () => reject(transaction.error);
  });
}
async function datasetsFor(spec) {
  return Promise.all((spec.evidenceIds || []).map(async id => {
    const item = await evidenceStore('get', id);
    if (!item) throw Error('Import the evidence file for this saved scenario on this device.');
    return item;
  }));
}
const presetKeys = new Set(['version','id','seed','year','serviceDate','assumption','edits','evidenceIds']);
function ordinary(spec) {
  return Object.keys(spec).every(key => presetKeys.has(key)) && (spec.seed ?? 2025) === 2025 &&
    (spec.year ?? 2025) === 2025 && (spec.serviceDate ?? '2025-10-15') === '2025-10-15' &&
    (spec.assumption ?? 'central') === 'central' && !spec.evidenceIds?.length;
}
function doubledFeeder(spec) {
  const [edit] = spec.edits || [];
  return ordinary(spec) && spec.edits?.length === 1 && edit.type === 'feeder_frequency' &&
    edit.zoneId === 'kajang' && Number(edit.value) === 2 &&
    Object.keys(edit).every(k => ['type','zoneId','value'].includes(k));
}
async function execute(spec) {
  const base = await baseline();
  if (doubledFeeder(spec) && ['Kajang · double feeder frequency','Feeder frequency · Kajang'].includes(spec.id)) {
    const run = remember(await data('kajang'));
    return {status:'complete',runId:run.runId};
  }
  if (ordinary(spec) && spec.id === base.scenario.id && !spec.edits?.length)
    return {status:'complete',runId:base.runId};
  const housing = spec.year > 2025 ? await housingStudy(spec) : undefined;
  const pair = await callPagesModel('run',{scenario:spec,datasets:await datasetsFor(spec),housing});
  remember(pair.reference);
  pair.result.comparisonRunId = pair.reference.runId;
  remember(pair.result);
  return {status:'complete',runId:pair.result.runId};
}
async function station(id, at) {
  const [stops, schedules, usage] = await Promise.all([
    read('/data/stations.geojson'), read('/data/departures.json'), data('station-usage')
  ]);
  const stop = stops.features.find(f => f.properties.id === id || f.id === id);
  if (!stop) throw Error('Station outside the prepared inventory');
  const after = at*60, rows = [], dates = new Set();
  for (const [patternId,p] of Object.entries(schedules[id] || {})) {
    dates.add(p.serviceDate);
    const base = {route:p.routeId,headsign:p.headsign,patternId};
    for (const t of p.starts) if (t >= after) rows.push({...base,minute:t/60,precision:'timetabled'});
    for (const w of p.frequencies) {
      if (after >= w.end || w.headway <= 0) continue;
      const first = Math.max(w.start,after);
      if (w.exact) {
        const t = w.start + Math.ceil((first-w.start)/w.headway)*w.headway;
        if (t < w.end) rows.push({...base,minute:t/60,precision:'timetabled'});
      } else {
        rows.push({...base,minute:first/60,precision:'frequency window',label:'Every '+w.headway/60+' min',start:w.start,end:w.end});
      }
    }
  }
  rows.sort((a,b) => a.minute-b.minute);
  return {station:stop.properties, rows:rows.slice(0,15), observedUsage:usage[id] || null,
    serviceDate:[...dates].sort().join(', ') || null, replayDate:'2025-10-15',
    sourceType:'scheduled weekday proxy', observationTime:null,
    status:rows.length?'scheduled':'no matched departure times'};
}
export async function pagesRequest(url, options = {}) {
  const {pathname,searchParams:q} = new URL(url, location.origin);
  const path = pathname.slice('/api/v1/'.length), parts = path.split('/');
  if (path === 'baseline') return baseline();
  if (path === 'runs' && options.method === 'POST') return execute(JSON.parse(options.body));
  if (path === 'diagnostics' || path === 'observations') return data(path);
  if (path === 'observations/buses') return data('buses');
  if (parts[0] === 'stations' && parts[2] === 'departures')
    return station(decodeURIComponent(parts[1]), Number(q.get('minute') ?? 480));
  if (parts[0] === 'runs') {
    const run = await byId(parts[1]);
    if (!parts[2]) return run;
    if (parts[2] === 'journey') {
      const [origin,destination,mode,period] = ['origin','destination','mode','period'].map(k => q.get(k));
      const stepFree = q.get('step_free') === 'true';
      const example = !stepFree && run.examples.find(j => j.origin===origin && j.destination===destination && j.mode===mode && j.period===period);
      if (example) return example;
      return {...await callPagesModel('journey',{effectiveScenario:run.effectiveScenario || run.scenario,
        origin,destination,mode,period,stepFree}), runId:run.runId};
    }
  }
  if (parts[0] === 'import' && options.method === 'POST') {
    if (options.body.size > 12000000) throw Error('Choose an evidence file smaller than 12 MB.');
    const file = options.body, filename = file.name || q.get('filename') || 'import.csv';
    if (!/\.(csv|parquet)$/i.test(filename)) throw Error('Choose a CSV or Parquet evidence file, or a saved scenario JSON.');
    const dataset = await callPagesModel('import',{kind:parts[1],file,filename});
    await evidenceStore('put',dataset);
    return {id:dataset.id,kind:dataset.kind,rows:dataset.rows?.length};
  }
  throw Error('This operation requires the desktop simulator.');
}
function csvValue(value) {
  const s = String(value ?? '');
  return /[",\r\n]/.test(s) ? '"'+s.replaceAll('"','""')+'"' : s;
}
export async function pagesExport(run, kind, engine) {
  if (kind === 'population') {
    const bytes = await callPagesModel('population',{effectiveScenario:run.effectiveScenario || run.scenario,runId:run.runId});
    return new Blob([bytes],{type:'application/zip'});
  }
  const reference = run.comparisonRunId ? await byId(run.comparisonRunId) : await baseline();
  const originals = new Map(reference.links.map(l => [l.id,l]));
  const rows = [['runId','engine','linkId','name','period','vehiclesPerHour','baselineVehiclesPerHour','changeVehiclesPerHour','speedKph','sourceType','spatialResolution','sampleEntries','vehiclesPerSampleEntry']];
  const metrics = (r,l,p) => engine === 'matsim' ? r.nativeRoadMetrics[l.id][p] : l.periods[p];
  for (const l of run.links) for (const p of Object.keys(l.periods)) {
    const metric = metrics(run,l,p);
    const prior = metrics(reference,originals.get(l.id),p).vehiclesPerHour;
    rows.push([run.runId,engine,l.id,l.name,p,metric.vehiclesPerHour,prior,+(metric.vehiclesPerHour-prior).toFixed(4),metric.speedKph,
      'modelled','representative regional corridor',metric.sampleCount,engine==='matsim'?run.engineProducts.matsim.weight:'']);
  }
  return new Blob([rows.map(r=>r.map(csvValue).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});
}
export async function housingStudy(spec) {
  // These files are native SILO results. Select the same policy inputs when available.
  const manifest = await data('manifest');
  const normal = edits => JSON.stringify((edits || []).map(e => Object.fromEntries(Object.entries(e).sort())));
  const studies = Object.values(manifest.housing || {});
  const match = studies.find(study => normal(study.scenario?.edits) === normal(spec.edits));
  return match ? read('/pages-data/' + match.path) : data('housing');
}
