import {chromium} from 'playwright';
import {mkdir,writeFile} from 'node:fs/promises';
const browser=await chromium.launch({channel:'chrome',headless:true,args:[]});
try{
 const page=await browser.newPage({viewport:{width:1440,height:900},deviceScaleFactor:1});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
 await page.goto('http://127.0.0.1:8765');await page.waitForFunction(()=>document.body.dataset.ready!==undefined,{},{timeout:18000}).catch(()=>{});
 await page.waitForTimeout(2000);await mkdir('output/playwright',{recursive:true});
 await page.screenshot({path:'output/playwright/region-smoke.png'});
 console.log(JSON.stringify({ready:await page.locator('body').getAttribute('data-ready'),errors:errors.slice(0,12),panel:(await page.locator('#panel').innerText()).slice(0,550)}));
 await writeFile('output/playwright/smoke-errors.json',JSON.stringify(errors));
}finally{await browser.close()}
