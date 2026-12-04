import assert from 'node:assert/strict';
import { chromium, webkit, devices } from 'playwright';
import { mkdir } from 'node:fs/promises';

const url = process.argv.slice(2).find(v => !v.startsWith('--')) || 'https://5hadowblaze.github.io/lintas-klang-valley/?view=people';
const phone = process.argv.includes('--phone'), safari = process.argv.includes('--webkit');
const browser = await (safari ? webkit.launch() : chromium.launch({channel:'chrome'}));
const page = await browser.newPage({
  ...(phone ? devices[safari ? 'iPhone 13' : 'Pixel 7'] : {viewport:{width:1440,height:900}}),
  reducedMotion:'reduce',
});
const errors = [];
page.on('pageerror',err => errors.push(err.message));
page.on('response',res => { if (res.status() >= 400) errors.push(res.status()+' '+res.url()); });
const stats = () => page.evaluate(() => window.lintasDiagnostics({people:true}));
const detail = async () => (await stats()).peopleDetail;
const mode = id => page.locator('#people-mode').selectOption(id);
const ready = id => page.waitForFunction(id => {
  const state = window.lintasDiagnostics?.({people:true});
  return state?.people?.ready && state.people.mode === id && state.peopleDetail;
},id,{timeout:120000});
const setHour = h => page.locator('#scrub').fill(String(60*h));
const panel = async () => {
  if (phone && !(await page.locator('#people-focus').isVisible()))
    await page.locator('.show-panel').click();
};
const closePanel = async () => {
  if (phone && await page.locator('.panel-close').isVisible()) await page.locator('.panel-close').click();
};
async function screenshot(name) {
  if (process.env.PEOPLE_CAPTURES) {
    await mkdir(process.env.PEOPLE_CAPTURES,{recursive:true});
    await page.screenshot({path:process.env.PEOPLE_CAPTURES+'/'+name+'.png'});
  }
}
try {
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:120000});
  await ready('presence');
  await closePanel();
  // A visible dot must receive a real map click. A filled data source alone is insufficient.
  await page.waitForTimeout(800);
  const mapBox = await page.locator('#map-main').boundingBox();
  const [x,y] = (await stats()).peopleScreen;
  if (phone) await page.touchscreen.tap(mapBox.x+x,mapBox.y+y);
  else await page.mouse.click(mapBox.x+x,mapBox.y+y);
  await page.waitForFunction(()=>window.lintasDiagnostics().people.selectedId === 'kuala-lumpur',null,{timeout:10000});
  await panel();
  await page.locator('#people-focus').selectOption('kuala-lumpur');
  const series = [];
  for (const hour of [0,8,12,18,23]) {
    await setHour(hour);
    const value = await detail();
    assert.equal(value.id,'kuala-lumpur');
    assert(value.present > 0 && Number.isFinite(value.delta));
    series.push([hour,Math.round(value.present),Math.round(value.delta)]);
  }
  assert.equal(series[0][2],0);
  assert(new Set(series.map(row => row[1])).size > 2);
  await setHour(12);
  const noon = await detail();
  assert(noon.inbound.length && noon.outbound.length && noon.profile?.length === 24);
  await closePanel();
  await page.waitForTimeout(450);
  await screenshot(phone ? 'phone-noon' : 'valley-noon');
  const before = (await stats()).people.resolution;
  await panel();
  await page.locator('[data-action="people-locate"]').click();
  await page.waitForFunction(before => window.lintasDiagnostics().people.resolution !== before,before,{timeout:30000});
  await page.waitForTimeout(750);
  await screenshot(phone ? 'phone-zoom' : 'city-detail');
  await mode('komuter');
  await ready('komuter');
  await panel();
  await page.locator('#people-focus').selectOption('ktmb:17800');
  await setHour(8);
  const rawang = await detail();
  const toSentral = rawang.outbound.find(row => row.id === 'ktmb:19100');
  assert.equal(toSentral?.value,117,'Rawang to KL Sentral in the 08:00 transaction hour');
  await setHour(12);
  assert.notEqual((await detail()).departures,rawang.departures);
  await closePanel();
  await mode('rapid');
  await ready('rapid');
  await panel();
  await page.locator('#people-focus').selectOption('rkl:KJ10');
  const klcc = await detail();
  assert.equal(klcc.outbound.find(row => row.id === 'rkl:KJ9')?.value,3106);
  assert.equal(klcc.inbound.find(row => row.id === 'rkl:KJ9')?.value,2792);
  assert(await page.locator('#scrub').isDisabled());
  await closePanel();
  await mode('');
  assert(await page.locator('#scrub').isEnabled());
  assert.equal(await page.locator('#scrub').getAttribute('max'),'1799');
  await mode('presence');
  await ready('presence');
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors,[]);
  console.log(JSON.stringify({url,phone,safari,series,rawangToSentral:toSentral.value,klccToAmpangPark:3106,errors}));
} catch(err) {
  console.error('People replay check',await page.locator('#people-readout').allTextContents(),await stats().catch(()=>null),errors);
  throw err;
} finally { await browser.close(); }
