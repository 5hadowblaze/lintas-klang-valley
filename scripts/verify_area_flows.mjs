import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import { dirname, join, resolve } from 'node:path';
import { parseArgs } from 'node:util';
import { chromium, devices, webkit } from 'playwright';
import { recordBrowser } from './browser_movie.mjs';

// node scripts/verify_area_flows.mjs [site-url] [--webkit] [--movie file.mp4] [--screenshots folder]
const { values, positionals } = parseArgs({ allowPositionals: true, options: {
  webkit: { type: 'boolean' }, movie: { type: 'string' }, screenshots: { type: 'string' },
} });
const url = new URL(positionals[0] || 'https://5hadowblaze.github.io/lintas-klang-valley/');
url.searchParams.set('view', 'people');
url.searchParams.set('hour', '8');
const viewport = { width: 390, height: 844 };
const browser = await (values.webkit ? webkit.launch() : chromium.launch({ channel: 'chrome' }));
const context = await browser.newContext({
  ...devices[values.webkit ? 'iPhone 13' : 'Pixel 7'], viewport, screen: viewport, deviceScaleFactor: 2,
  reducedMotion: 'no-preference',
});
const page = await context.newPage();
const quick = page.locator('#people-quick');
const errors = [];
page.on('pageerror', e => errors.push(e.message));
page.on('response', r => { if (r.status() >= 400 && r.url().startsWith(url.origin)) errors.push(r.status() + ' ' + r.url()); });
const stats = (id = 'kajang') => page.evaluate(id => window.lintasDiagnostics({ people: id, rendered: true }), id);
const pause = ms => page.waitForTimeout(ms);
const log = [];
let movie, movieResult;
function mark(event) {
  const ms = Math.max(0, Math.round(Date.now() - (movie?.start ?? start)));
  log.push({ ms, event });
}
async function screenshot(name) {
  if (values.screenshots) await page.screenshot({ path: join(values.screenshots, name + '.png'), scale: 'css' });
}
async function selectHour(hour) {
  await quick.locator('[data-people-hour="' + hour + '"]').tap();
  await page.waitForFunction(h => {
    const d = window.lintasDiagnostics({ people: 'kajang', rendered: true });
    return Math.floor(d.minute / 60) === h && d.people.selectedId === 'kajang'
      && d.people.flowPhase === (h === 8 ? 'outbound' : 'returning') && d.people.renderedArrows > 0;
  }, hour);
  assert.equal(await quick.locator('[data-people-hour="' + hour + '"]').getAttribute('aria-pressed'), 'true');
}
async function verifyPhase(hour) {
  const phase = hour === 8 ? 'outbound' : 'returning';
  const d = await stats();
  const rows = d.peopleDetail.residentFlows[phase];
  const other = rows.filter(r => r.id !== 'kajang' && r.count > 0);
  assert(other.length > 1 && rows.some(r => r.id === 'kajang' && r.count > 0));
  const expected = other.map(r => [hour === 8 ? 'kajang' : r.id, hour === 8 ? r.id : 'kajang', r.count]);
  const sorted = rows => rows.map(row => JSON.stringify(row)).sort();
  const routes = d.people.flowRoutes;
  assert.deepEqual(sorted(routes.map(r => [r.origin, r.destination, r.count])), sorted(expected));
  const sameArea = rows.find(r => r.id === 'kajang').count;
  const sum = list => list.reduce((v, r) => v + r.count, 0);
  assert(Math.abs(sum(routes) + sameArea - sum(rows)) < 0.01);
  assert(d.people.renderedArrows > 0 && d.people.renderedArrows <= routes.length);
  assert.match(await quick.innerText(), hour === 8 ? /Leaving home/i : /Returning home/i);
  assert.match(await quick.innerText(), /Kajang residents/i);
  const top = [...other].sort((a, b) => b.count - a.count)[0];
  assert.equal((await quick.locator('.quick-route span').innerText()).trim(), (hour === 8 ? 'Top destination · ' : 'Top origin · ') + top.name);
  assert.equal((await quick.locator('.quick-route b').innerText()).replace(/\D/g, ''), String(Math.round(top.count)));
  return { hour, phase, routes: routes.length, rendered: d.people.renderedArrows, crossArea: sum(routes),
    sameArea, total: sum(rows), top: { id: top.id, name: top.name, trips: top.count } };
}
async function verifyMotion(hour) {
  // Verify painted pixels as well as motion along one directed route. A longitude/latitude
  // dot product measures progress toward the destination independently of the path fraction.
  await page.waitForFunction(() => {
    const c = document.querySelector('#map-main .people-flow-particles');
    const d = window.lintasDiagnostics().people;
    if (!c || !d.particleSample || !d.particleCount) return false;
    const data = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    return data.some((value, i) => i % 4 === 3 && value > 80);
  });
  let before, after;
  for (let attempt = 0; attempt < 6; attempt++) {
    before = (await stats()).people;
    await pause(180);
    after = (await stats()).people;
    const a = before.particleSample, b = after.particleSample;
    if (a && b && a.origin === b.origin && a.destination === b.destination && b.fraction > a.fraction) break;
  }
  const a = before.particleSample, b = after.particleSample;
  assert(a && b && a.origin === b.origin && a.destination === b.destination && b.fraction > a.fraction);
  assert(after.particleFrame > before.particleFrame);
  assert.equal(hour === 8 ? b.origin : b.destination, 'kajang');
  const from = (await stats(b.origin)).peopleDetail, to = (await stats(b.destination)).peopleDetail;
  assert.equal(from.id, b.origin); assert.equal(to.id, b.destination);
  const delta = b.coordinate.map((v, i) => v - a.coordinate[i]);
  assert(delta[0] * (to.lon - from.lon) * Math.cos(from.lat * Math.PI / 180) ** 2 + delta[1] * (to.lat - from.lat) > 0);
  return { particles: after.particleCount, origin: b.origin, destination: b.destination };
}
async function verifyDetails(phase) {
  const section = page.locator('#people-readout .resident-section');
  await quick.locator('[data-action="people-details"]').tap();
  await section.waitFor({ state: 'visible' });
  const all = section.locator('details[data-flow-list="resident"]');
  if (await all.count() && !await all.evaluate(el => el.open)) await all.locator('summary').tap();
  const shown = await section.locator('li:visible').evaluateAll(items => items.map(row => [
    row.querySelector('span').textContent, Number(row.querySelector('b').textContent.replace(/[^0-9]/g, '')),
  ]));
  const data = (await stats()).peopleDetail.residentFlows[phase];
  const expected = data.filter(r => r.id !== 'kajang' && r.count >= .5)
    .sort((a,b) => b.count - a.count).map(r => [r.name, Math.round(r.count)]);
  assert.deepEqual(shown, expected);
  const within = section.locator('.people-od p').filter({ hasText: 'Within Kajang' });
  assert.equal(Number((await within.innerText()).replace(/[^0-9]/g, '')), Math.round(data.find(r => r.id === 'kajang').count));
}
const start = Date.now();
try {
  if (values.screenshots) await mkdir(values.screenshots, { recursive: true });
  await page.goto(url.href, { waitUntil: 'domcontentloaded', timeout: 120000 });
  await page.waitForFunction(() => {
    const d = window.lintasDiagnostics?.({ people: 'kajang', rendered: true });
    return d?.people?.ready && d.people.renderedPoints > 0 && d.peopleDetail?.id === 'kajang' && d.peopleScreen;
  }, null, { timeout: 120000 });
  const close = page.locator('.panel-close');
  if (await close.isVisible()) await close.tap();
  await pause(700);
  const before = await stats();
  assert.equal(Math.floor(before.minute / 60), 8);
  assert.equal(before.people.flowRoutes.length, 0, 'Idle map should have no selected flow paths');
  const box = await page.locator('#map-main').boundingBox();
  const [x, y] = before.peopleScreen;
  const tap = { x: x + box.x, y: y + box.y };
  const onMap = await page.evaluate(p => document.elementFromPoint(p.x, p.y)?.closest('#map-main') != null, tap);
  assert(onMap, 'A phone user must be able to tap the actual Kajang map point');
  if (values.movie) {
    await mkdir(dirname(resolve(values.movie)), { recursive: true });
    movie = await recordBrowser(page, viewport, resolve(values.movie));
  }
  mark('Regional map, 08:00 MYT');
  await screenshot('01-region'); await pause(movie ? 1150 : 100);
  await page.touchscreen.tap(tap.x, tap.y);
  await quick.waitFor({ state: 'visible' });
  await selectHour(8);
  const morning = await verifyPhase(8);
  mark('Kajang selected, morning departures');
  const morningMotion = await verifyMotion(8);
  await screenshot('02-morning'); await pause(movie ? 3100 : 100);
  await selectHour(18);
  const evening = await verifyPhase(18);
  mark('Evening arrivals home');
  const eveningMotion = await verifyMotion(18);
  await screenshot('03-evening'); await pause(movie ? 3100 : 100);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.waitForFunction(() => {
    const p = window.lintasDiagnostics({ rendered: true }).people;
    return p.reducedMotion && p.particleCount === 0 && !document.querySelector('.people-flow-particles') && p.renderedArrows > 0;
  });
  const frame = (await stats()).people.particleFrame;
  await pause(300);
  assert.equal((await stats()).people.particleFrame, frame);
  assert.deepEqual(await verifyPhase(18), evening);
  mark('Reduced motion, stationary evening arrows');
  await screenshot('04-reduced'); await pause(movie ? 1250 : 100);
  await verifyDetails('returning');
  mark('Evening inspector, all counterpart areas and within-Kajang trips');
  await screenshot('05-all-areas'); await pause(movie ? 1450 : 100);
  if (movie) { movieResult = await movie.stop(); movie = null; }
  await page.locator('.panel-close').tap();
  await selectHour(8);
  assert.deepEqual(await verifyPhase(8), morning);
  await verifyDetails('outbound');
  assert.equal((await stats()).people.particleCount, 0);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({ url: url.href, browser: values.webkit ? 'WebKit' : 'Chrome', viewport, tap,
    morning, morningMotion, evening, eveningMotion, reducedMotion: true, events: log,
    movie: movieResult && { path: values.movie, frames: movieResult.sourceFrames, seconds: movieResult.durationSeconds } }, null, 2));
} catch (e) {
  const d = await stats().catch(() => ({}));
  console.error('Kajang verification failed', { card: await quick.allTextContents(), selection: d.people?.selectedId,
    phase: d.people?.flowPhase, arrows: d.people?.renderedArrows, minute: d.minute, errors });
  throw e;
} finally {
  if (movie) await movie.stop().catch(() => {});
  await browser.close();
}
