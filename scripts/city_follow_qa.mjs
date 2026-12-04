// Start the built local app, then run e.g. node scripts/city_follow_qa.mjs 240.
// Ordinary controls select and play trips. Read-only diagnostics report the
// vehicle screen position alongside the actual DOM bounds of its source badge.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdir,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {chromium} from 'playwright';

const speed=Number(process.argv[2]||60);
if(![60,240].includes(speed))throw Error('Choose 60 or 240 times playback.');
const target=process.argv[3]||'evidence/follow-frame-'+speed+'.json';
const base=process.env.LINTAS_URL||'http://127.0.0.1:8765';
const viewport={width:1440,height:900};
const browser=await chromium.launch({channel:'chrome',headless:true});
const page=await browser.newPage({viewport,deviceScaleFactor:1});
const errors=[],results=[];
const report={run:null,build:execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim(),
  started:new Date().toISOString(),base,speed,viewport,devicePixelRatio:1,errors,results};
const modes=['transit','cycle','motorcycle','taxi','freight','car'];
const speedControl=page.locator('[data-action="speed"]');
async function changeSpeed(value){
  for(let i=0;i<4;i++){
    if(Number.parseInt(await speedControl.innerText(),10)===value)return;
    await speedControl.click();
  }
  throw Error('Could not set UI playback speed to '+value);
}
try{
  page.on('pageerror',e=>errors.push(e.message));
  const run=await (await page.request.get(base+'/api/v1/baseline')).json();report.run=run.runId;
  await page.goto(base);await page.waitForFunction(()=>document.body.dataset.ready==='true',{},{timeout:60000});
  await page.locator('button[data-nav="explore"]').click();await page.locator('[data-tab="journeys"]').click();
  for(const mode of modes){
    await changeSpeed(1);
    const index=run.examples.findIndex(j=>j.mode===mode&&j.feasible!==false),j=run.examples[index];
    assert(j,'Missing '+mode+' journey');
    await page.locator('[data-example="'+index+'"]').click();
    if(mode==='taxi')await page.locator('[data-movement="0"]').click();
    await page.waitForTimeout(1400);
    await page.waitForFunction(()=>window.lintasDiagnostics().map?.followed?.screen?.length);
    await changeSpeed(speed);
    const end=(mode==='taxi'?j.vehicles.at(-1):j.legs.at(-1)).endMinute;
    const recording=page.evaluate(async({end,mode})=>{
      const states={},out=[],tagClipped=[],start=performance.now();
      let ticks=0,maxLag=0,lastSample=-1;
      return new Promise((resolve,reject)=>{
        function frame(t){
          const d=window.lintasDiagnostics(),o=d.map.followed;
          if(o&&t-lastSample>=80){
            lastSample=t;ticks++;
            maxLag=Math.max(maxLag,Math.hypot(o.screen[0]-o.viewport[0]/2,o.screen[1]-o.viewport[1]/2));
            const state=o.mode+' / '+o.phase;states[state]=(states[state]||0)+1;
            if(!o.safeFrame&&out.length<12)out.push({minute:d.minute,mode:o.mode,screen:o.screen,viewport:o.viewport});
            const tag=document.querySelector('.lintas-follow-tag');
            if(tag){
              const b=tag.getBoundingClientRect(),host=document.querySelector('#map-main').getBoundingClientRect();
              if((b.left<host.left||b.right>host.right||b.top<host.top||b.bottom>host.bottom)&&tagClipped.length<12)
                tagClipped.push({minute:d.minute,screen:o.screen,tag:[b.left,b.top,b.right,b.bottom]});
            }
          }
          if(d.minute>=end){resolve({mode,ticks,states,out,tagClipped,maxLag,wallSeconds:(t-start)/1000});return;}
          if(t-start>100000){reject(Error('Clock did not complete '+mode));return;}
          requestAnimationFrame(frame);
        }
        requestAnimationFrame(frame);
      });
    },{end,mode});
    if(mode==='car'){
      for(let i=0;i<2;i++){await page.waitForTimeout(1250);await page.locator('[data-action="view"]').click();}
    }
    const record=await recording;
    results.push(record);await mkdir(path.dirname(target),{recursive:true});await writeFile(target,JSON.stringify(report,null,2));
    console.log(mode,record.ticks+' samples',record.out.length+' outside frame',record.tagClipped.length+' clipped labels');
  }
  assert.equal(errors.length,0);assert(results.every(r=>r.ticks>0&&!r.out.length&&!r.tagClipped.length));
}finally{await browser.close();}
