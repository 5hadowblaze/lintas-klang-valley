import assert from 'node:assert/strict';
import { chromium, devices, webkit } from 'playwright';

const url = process.argv.slice(2).find(arg => !arg.startsWith('--')) || 'https://5hadowblaze.github.io/lintas-klang-valley/';
const mobile = !process.argv.includes('--desktop');
const safari = process.argv.includes('--webkit');
const browser = safari ? await webkit.launch() : await chromium.launch({channel:'chrome', headless:true});
const page = await browser.newPage({
  ...(safari && mobile ? devices['iPhone 13'] : {}),
  viewport:mobile ? {width:390,height:844} : {width:1440,height:900},
  deviceScaleFactor:mobile ? 2 : 1, isMobile:mobile, hasTouch:mobile,
});
const errors = [], requests = [];
page.on('pageerror', error => errors.push(error.message));
page.on('response', response => {
  if (response.status() >= 400) errors.push(response.status() + ' ' + response.url());
});
page.on('request', request => requests.push(request.url()));
const state = () => page.evaluate(() => window.lintasDiagnostics());
const action = key => page.locator('button[data-action="' + key + '"]:visible').first();
try {
  await page.goto(url, {waitUntil:'domcontentloaded',timeout:120000});
  await page.waitForFunction(() => document.body.dataset.ready === 'true', null, {timeout:120000});
  await page.waitForFunction(() => {
    const map = window.lintasDiagnostics().map;
    return map?.scheduledPatterns > 0 && map.hasBuildings;
  }, null, {timeout:90000});
  const base = await state();
  assert.equal(base.runId, 'KV-AF1FEC4FC0A3');
  assert(base.map.scheduledPatterns > 0 && base.map.hasBuildings);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.locator('#place-search').fill('KLCC');
  await page.locator('#matches button').first().click();
  await page.waitForFunction(() => window.lintasDiagnostics().camera.zoom > 14);
  await action('toggle-compare').click();
  await page.waitForFunction(() => window.lintasDiagnostics().compare, null, {timeout:60000});
  const comparison = await state();
  assert.notEqual(comparison.scenarioId,base.runId);
  await action('toggle-compare').click();
  const studio = page.locator('[data-nav="scenarios"]:visible');
  if (mobile) await studio.tap();
  else await studio.click();
  await page.locator('#edit-type').selectOption('parking');
  await page.locator('#edit-zone').selectOption('petaling-jaya');
  await page.locator('#edit-value').fill('4.5');
  await page.getByRole('button',{name:'Run scenario', exact:true}).click();
  await page.waitForFunction(prior => {
    const d = window.lintasDiagnostics();
    return d.scenarioId && d.scenarioId !== prior;
  }, comparison.scenarioId, {timeout:150000});
  const custom = await state();
  // WebKit records worker subrequests on its worker target. Check them here in Chromium.
  if (!safari) assert(requests.some(path => path.includes('pages-model/') && path.includes('wasm')));
  assert(requests.some(path => path.includes('/city/archives/')));
  assert(!requests.some(path => /\/api\/v1\//.test(path)));
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({url,engine:safari ? 'WebKit' : 'Chromium',viewport:page.viewportSize(),baseline:base.runId,
    kajang:comparison.scenarioId,customParking:custom.scenarioId,scheduledPatterns:base.map.scheduledPatterns,
    pageErrors:errors,requests:requests.length}));
} catch (error) {
  console.error(JSON.stringify({errors,message:await page.locator('#map-message').allTextContents(),
    toast:await page.locator('#toast').allTextContents(), visible:(await page.locator('body').innerText()).slice(0,1100)}));
  throw error;
} finally {
  await browser.close();
}
