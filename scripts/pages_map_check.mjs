// Run from the project root: node scripts/pages_map_check.mjs [evidence-directory].
// Builds an isolated Pages map, tests it under a project prefix on a server
// that always sends HTTP 200, and compares the browser's results to Python's
// reference router. The application service and network are unnecessary.
import assert from 'node:assert/strict';
import {createReadStream} from 'node:fs';
import {cp,mkdir,mkdtemp,readFile,rm,stat,writeFile} from 'node:fs/promises';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import {build} from 'vite';
import {chromium} from 'playwright';

const REFERENCE=[
  "5a3b1a2664d2aa73c0eafd81573ee5b56b63938ef7c7adf8cb4186e95a756ed0",
  "6f1889a6435df6024980ee3920dff15a626ae453853b69416b52a7d52a33bc2a",
  "34dfb8cdf340eeceaab82bd13e339100ec19c58c19543d05fb14dae7a7e1f100"
];
const root=process.cwd(),scratch=await mkdtemp(path.join(os.tmpdir(),'lintas-pages-map-'));
const prefix='/mobility-atlas/',site=path.join(scratch,'mobility-atlas');
const output=path.resolve(process.argv[2]||'evidence/pages-map');
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css','.json':'application/json','.geojson':'application/geo+json'};
const server=http.createServer(async(req,res)=>{
  const name=decodeURIComponent(new URL(req.url,'http://localhost').pathname);
  const local=path.resolve(scratch,'.'+name);
  if(!local.startsWith(site+path.sep)){res.writeHead(404);res.end();return;}
  try{
    const s=await stat(local);if(!s.isFile())throw Error();
    res.writeHead(200,{'Content-Type':mime[path.extname(local)]||'application/octet-stream','Content-Length':s.size});
    createReadStream(local).on('error',()=>res.destroy()).pipe(res);
  }catch{res.writeHead(404);res.end();}
});
let browser;
try{
  process.env.VITE_PAGES='true';
  await build({configFile:false,root,base:prefix,publicDir:false,logLevel:'silent',build:{outDir:site,
    rollupOptions:{input:path.join(root,'scripts/pages_map_fixture.html')}}});
  execFileSync(process.env.PYTHON||'python3',['scripts/pages_map.py',site],{stdio:'inherit'});
  await mkdir(path.join(site,'data'),{recursive:true});
  for(const f of ['routes.geojson','stations.geojson','boundary.geojson','service-patterns.json'])
    await cp(path.join(root,'public/data',f),path.join(site,'data',f));
  const index=JSON.parse(await readFile(path.join(site,'city/pages-archives.json'),'utf8'));
  const canonical=JSON.parse(await readFile('public/city/manifest.json','utf8'));
  for(const [name,item] of Object.entries(index.archives)){
    const h=createHash('sha256');
    for(let i=0;i<item.chunks;i++)h.update(await readFile(path.join(site,'city',item.directory,i+'.part')));
    assert.equal(h.digest('hex'),canonical.assets[name+'.pmtiles'].sha256);
  }
  await mkdir(output,{recursive:true});
  await new Promise((resolve,reject)=>server.once('error',reject).listen(0,'127.0.0.1',resolve));
  const url='http://127.0.0.1:'+server.address().port+prefix;
  browser=await chromium.launch({channel:'chrome',headless:true});
  const page=await browser.newPage({viewport:{width:390,height:844},screen:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true});
  const requests=[],errors=[];
  page.on('response',r=>{const a=new URL(r.url());if(a.protocol==='http:')requests.push({url:a.pathname,status:r.status(),bytes:Number(r.headers()['content-length']||0)});});
  page.on('pageerror',e=>errors.push(e.message));
  const probe=await page.request.get(url+'city/'+index.archives['klang-valley'].directory+'/0.part',{headers:{Range:'bytes=0-127'}});
  assert.equal(probe.status(),200);assert.equal((await probe.body()).length,index.archives['klang-valley'].size);
  await page.goto(url+'scripts/pages_map_fixture.html');
  await page.waitForFunction(()=>document.body.dataset.ready==='true'||document.body.dataset.error);
  assert.equal(await page.locator('body').getAttribute('data-error'),null);
  await page.waitForTimeout(650);
  const opening=await page.evaluate(()=>city.stats());assert.equal(opening.scheduledPatterns,320);assert(opening.loadedTiles>5);
  await page.screenshot({path:path.join(output,'region.png')});
  await page.tap('#kl');await page.waitForFunction(()=>city.stats().glbAssets.landmarks==='ready');await page.waitForTimeout(650);
  await page.screenshot({path:path.join(output,'klcc.png')});
  await page.tap('#bus');await page.waitForFunction(()=>city.stats().glbAssets.fleet==='ready'&&city.stats().followed?.safeFrame);
  const followed=await page.evaluate(()=>city.stats().followed);await page.screenshot({path:path.join(output,'bus.png')});
  await page.tap('#route');
  const box=await page.locator('#map').boundingBox(),nodes=[[101.6878,3.1324],[101.6847,3.1342]];
  for(const [x,y] of await page.evaluate(points=>points.map(p=>city.project(p)),nodes)){
    await page.touchscreen.tap(box.x+x,box.y+y);await page.waitForTimeout(150);
  }
  await page.tap('#finish');await page.waitForFunction(()=>window.drawn||window.drawError);
  const drawn=await page.evaluate(()=>window.drawn);assert(drawn,await page.evaluate(()=>window.drawError));
  const cases=[drawn,...await page.evaluate(async()=>{
    const points=[[101.791,2.982],[101.8,3.001]];
    return [await drawStreet(points),await drawStreet(points.slice().reverse())];
  })];
  assert.deepEqual(cases.map(g=>g.coordinates.length),[53,139,141]);
  const reject=await page.evaluate(async()=>{try{await drawStreet([[101,2.3],[101.7,3.2]]);return '';}catch(e){return e.message;}});
  assert.match(reject,/120 m/);
  // Frozen outputs from server.map_streets.StreetGraph.via. The hash covers
  // every directed coordinate, including departures on different carriageways.
  const hashes=cases.map(g=>createHash('sha256').update(JSON.stringify(g.coordinates)).digest('hex'));
  assert.deepEqual(hashes,REFERENCE);
  const bad=requests.filter(r=>r.status>=400||!r.url.startsWith(prefix)||r.url.includes('/api/')||/\.(pmtiles|npz)$/.test(r.url));
  assert.deepEqual(bad,[]);assert.deepEqual(errors,[]);
  const parts=requests.filter(r=>r.url.endsWith('.part')),tiles=requests.filter(r=>r.url.endsWith('.bin.gz'));
  assert(parts.length&&parts.every(r=>r.status===200&&r.bytes<=262144));assert(tiles.length>0&&tiles.length<24);
  const result={viewport:[390,844],devicePixelRatio:2,rangeProbe:probe.status(),archiveParts:parts.length,
    streetTiles:tiles.length,streetTransferBytes:tiles.reduce((a,t)=>a+t.bytes,0),pointCounts:cases.map(g=>g.coordinates.length),
    regionalStatus:opening.windowStatus,scheduledPatterns:opening.scheduledPatterns,followed,errors};
  await writeFile(path.join(output,'result.json'),JSON.stringify(result,null,2));console.log(JSON.stringify(result));
}finally{
  await browser?.close();
  if(server.listening)await new Promise(resolve=>server.close(resolve));
  await rm(scratch,{recursive:true,force:true});
}
