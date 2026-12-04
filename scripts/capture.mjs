import { chromium } from 'playwright';
import { recordBrowser } from './browser_movie.mjs';
import { execFileSync } from 'node:child_process';
import { mkdir, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
const series = process.argv[2] || 'final',
  requested = process.argv.slice(3);
if (!/^[a-z0-9-]+$/.test(series)) throw Error('Invalid series name');
const folder = resolve('evidence', series);
await mkdir(folder, { recursive: true });
const base = process.env.LINTAS_URL || 'http://127.0.0.1:8765';
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const build = execFileSync('git', ['rev-parse', 'HEAD'], {
  encoding: 'utf8',
}).trim();
const delay = (p, ms) => p.waitForTimeout(ms);
const act = (p, id) =>
  p
    .locator('[data-action="' + id + '"]:visible')
    .first()
    .click();
async function search(p, q) {
  await p.locator('#place-search').fill(q);
  await p.locator('#matches button').first().click();
  await delay(p, 1750);
}
async function region(p, log) {
  await log('Regional opening');
  await delay(p, 1500);
  await act(p, 'orbit');
  await log('Orbit');
  await delay(p, 1450);
  await search(p, 'KLCC / Petronas');
  await log('KLCC street camera');
  await delay(p, 1600);
  await search(p, 'Port Klang');
  await log('Outer municipality');
  await delay(p, 1200);
}
let dataset;
async function example(p, mode) {
  await p.locator('button[data-nav="explore"]').click();
  await p.locator('[data-tab="journeys"]').click();
  const index = dataset.examples.findIndex(
    (j) => j.mode === mode && j.feasible !== false,
  );
  if (index < 0) throw Error('Missing example ' + mode);
  await p.locator('[data-example="' + index + '"]').click();
  await delay(p, 1550);
}
async function leg(p, i) {
  await p.locator('[data-leg="' + i + '"]').click();
  await delay(p, 1200);
}
const shots = {
  '01-region': region,
  '02-transfers': async (p, log) => {
    await example(p, 'transit');
    await log('Follow traveller from home');
    await act(p, 'speed');
    await act(p, 'speed');
    const j = dataset.examples.find((j) => j.mode === 'transit');
    for (const [minute, event] of [
      [j.legs[1].startMinute, 'At feeder boarding point'],
      [j.vehicles[0].startMinute, 'Board feeder'],
      [j.legs[2].startMinute, 'Transfer walk'],
      [j.vehicles[1].startMinute, 'Board train'],
      [j.legs[3].startMinute, 'Alight and walk'],
      [j.legs[3].endMinute, 'Destination'],
    ]) {
      await waitClock(p, minute);
      if(event==='Board train')await waitPhase(p,'passenger','rail');
      if(event==='Destination')await waitPhase(p,'arrived');
      await log(event);
    }
    await delay(p,850);
    await p.locator('#step-free').check();
    await p.getByRole('button', { name: 'Trace journey', exact: true }).click();
    await delay(p, 1650);
    await log('Step-free request and mapped limitations');
  },
  '03-riders': async (p, log) => {
    await example(p, 'cycle');
    await log('Cyclist starting');
    await act(p, 'speed');
    await delay(p, 3500);
    await log('Cycle crossing');
    await example(p, 'motorcycle');
    await log('Motorcycle');
    await delay(p, 4800);
  },
  '04-kerb': async (p, log) => {
    await example(p, 'taxi');
    await p.locator('[data-movement="0"]').click();
    await waitPhase(p,'empty approach','taxi');
    await log('Empty approach');
    await act(p, 'speed');
    await act(p, 'speed');
    const v = dataset.examples.find((j) => j.mode === 'taxi').vehicles;
    await waitClock(p, v[1].startMinute);
    await log('Occupied after pickup');
    await waitClock(p, v[2].startMinute);
    await log('Empty after drop-off');
    await delay(p, 800);
    await example(p, 'freight');
    await log('Goods vehicle');
    await act(p,'speed'); // Return from 240× to 1× to inspect the stop.
    await p.locator('[data-stage="loading"]').click();
    await waitPhase(p,'loading');
    await delay(p,1200);await log('Loading at destination');
  },
  '05-car': async (p, log) => {
    await example(p, 'car');
    await log('AM car following');
    await act(p, 'speed');
    await delay(p, 2600);
    await log('Early turns');
    await act(p, 'speed');
    await delay(p, 4900);
    await act(p, 'view');
    await log('Overhead through the corridor');
    await delay(p, 4300);
    await act(p, 'junction');
    await p.locator('#junction-turn').click();
    await delay(p, 900);
    await log('Native SUMO queue at Kajang junction');
    await delay(p, 6500);
    await log('Selected car turns through the junction');
    await delay(p, 1800);
  },
  '06-station': async (p, log) => {
    for (const [q, kind] of [
      ['PJ133 SHERATON PJ', 'Bus'],
      ['TAMAN JAYA', 'Elevated train'],
      ['KLCC', 'Underground train'],
    ]) {
      const slider = p.locator('#scrub');
      await slider.focus();
      await slider.fill('480');
      await slider.dispatchEvent('change');
      if (kind === 'Underground train') {
        await act(p, 'toggle-layers');
        await p.locator('[data-layer="underground"]').check();
        await act(p, 'toggle-layers');
      }
      await p.locator('#place-search').fill(q);
      const found = p
        .locator('#matches button')
        .filter({ hasText: kind === 'Bus' ? /bus station/i : /rkl station/i });
      await found.first().click();
      await delay(p, 1600);
      await act(p, 'replay-stop');
      await log(kind + ' approaching');
      await delay(p, 1800);
      await log(kind + ' at stop');
      await delay(p, 2400);
      await log(kind + ' departing');
    }
    await search(p, 'KL Sentral');
    await log('Station timetable and observed gate entries');
    await delay(p, 1600);
  },
  '07-comparison': async (p, log) => {
    await p.locator('button[data-nav="scenarios"]').click();
    await p.getByRole('button', { name: 'Run scenario', exact: true }).click();
    await p.getByText('Compared with baseline', { exact: true }).waitFor();
    await act(p, 'toggle-compare');
    await p.waitForFunction(() =>
      document.querySelector('#map-other .maplibregl-canvas'),
    );
    await delay(p, 1500);
    await log('Locked maps');
    await act(p, 'inspect-change');
    await delay(p, 1600);
    await log('Selected signed link');
    await act(p, 'play');
    await scrub(p, 1020);
    await log('Evening peak');
    await delay(p, 900);
    await scrub(p, 480);
    await log('Scrub backward');
    await act(p, 'play');
    await delay(p, 1300);
  },
  '08-recovery': async (p, log, movie) => {
    await search(p, 'KLCC / Petronas');
    await log('Dense downtown');
    await pan(p);
    await movie.resize({ width: 420, height: 800 });
    await delay(p, 750);
    await log('Narrow viewport');
    await search(p, 'Kuala Langat');
    await log('Outer area');
    await movie.resize({ width: 1440, height: 900 });
    await delay(p, 750);
    await log('Desktop restored');
    await act(p, 'reset');
    await delay(p, 1300);
    await act(p, 'clock-mode');
    await p.locator('[data-clock="observed"]').click();
    await p.waitForFunction(() => window.lintasDiagnostics().map.observedVehicles > 0);
    const target = await p.evaluate(() => {
      const map = document.querySelector('#map-main').getBoundingClientRect();
      return window.lintasDiagnostics({observedPositions:true}).observedPositions
        .map(({id,screen:[x,y]}) => ({id,x:map.left+x,y:map.top+y,
          distance:Math.hypot(x-map.width/2,y-map.height/2)}))
        .sort((a,b) => a.distance-b.distance)
        .find(({x,y}) => document.elementFromPoint(x,y)?.tagName==='CANVAS');
    });
    if (!target) throw Error('No visible GPS vehicle');
    await p.mouse.click(target.x,target.y);
    await act(p,'follow-picked');
    await delay(p,1650);
    const before = await p.evaluate(() => window.lintasDiagnostics().map.followed);
    if (!before?.safeFrame) throw Error('GPS vehicle missing from the inspection camera');
    await log('Saved GPS snapshot');
    await p.route('**/api/v1/observations/buses?online=true', (route) =>
      route.abort('internetdisconnected'),
    );
    await act(p, 'clock-mode');
    await p.locator('[data-clock="refresh"]').click();
    await p.getByText(/Feed interrupted · last available positions/).waitFor();
    await delay(p, 1400);
    const after = await p.evaluate(() => window.lintasDiagnostics().map.followed);
    if (after?.id !== before.id || !after.safeFrame ||
        JSON.stringify(after.coordinates) !== JSON.stringify(before.coordinates))
      throw Error('Last known position or selected bus changed during feed interruption');
    await log('Interrupted refresh retains positions');
  },
  '09-portrait': async (p, log) => {
    await search(p, 'KLCC / Petronas');
    await log('Portrait downtown');
    await act(p, 'close-selection');
    await p.locator('.show-panel').click();
    await delay(p, 900);
    await log('Mobile inspector');
    await p.locator('.panel-close').click();
    await search(p, 'Kuala Langat');
    await log('Portrait outer area');
    await delay(p, 1300);
  },
};
async function waitPhase(p,phase,mode){
  await p.waitForFunction(({phase,mode})=>{
    const f=window.lintasDiagnostics().map?.followed;
    return f?.phase===phase&&(!mode||f.mode===mode)&&f.screen[0]>=0&&f.screen[0]<=f.viewport[0]&&f.screen[1]>=0&&f.screen[1]<=f.viewport[1];
  },{phase,mode},{timeout:10000});
}
async function waitClock(p, minute) {
  await p.waitForFunction(
    (n) => window.lintasDiagnostics().minute >= n,
    minute,
    { timeout: 45000 },
  );
}
async function scrub(p, m) {
  const r = await p.locator('#scrub').boundingBox();
  await p.mouse.click(
    r.x + 5 + ((r.width - 10) * m) / 1799,
    r.y + r.height / 2,
  );
}
async function pan(p) {
  const box = await p.locator('#map-main').boundingBox();
  await p.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.56);
  await p.mouse.down();
  await p.mouse.move(box.x + box.width * 0.25, box.y + box.height * 0.38, {
    steps: 25,
  });
  await p.mouse.up();
  await delay(p, 500);
}
try {
  for (const [name, sequence] of Object.entries(shots)) {
    if (requested.length && !requested.includes(name)) continue;
    const viewport =
        name === '09-portrait'
          ? { width: 420, height: 800 }
          : { width: 1440, height: 900 },
      context = await browser.newContext({
        viewport,
        deviceScaleFactor: 1,
      });
    const page = await context.newPage(),
      errors = [],
      events = [];
    page.setDefaultTimeout(7000);
    page.on('pageerror', (err) => errors.push(err.message));
    let movie,
      timedFrames,
      issue = null;
    let start = Date.now();
    const log = async (event) =>
      events.push({
        seconds: (Date.now() - start) / 1000,
        event,
        view: await page.evaluate(
          () =>
            window.lintasDiagnostics?.() ?? {
              clock: document.querySelector('#clock')?.textContent,
            },
        ),
      });
    try {
      const resp = await context.request.get(base + '/api/v1/baseline');
      dataset = await resp.json();
      await page.addInitScript(() => {
        const frames = [],
          motion = [];
        window.captureFrameTrace = frames;
        window.captureMotion = motion;
        let previous,
          lastProbe = 0;
        function tick(t) {
          if (previous !== undefined)
            frames.push([Math.round(t), +(t - previous).toFixed(2)]);
          if (t - lastProbe > 160 && window.lintasDiagnostics) {
            const state = window.lintasDiagnostics();
            if (state.map?.followed)
              motion.push({
                t: Math.round(t),
                minute: state.minute,
                ...state.map.followed,
              });
            lastProbe = t;
          }
          previous = t;
          requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
      });
      await page.goto(base);
      await page.locator('#clock').waitFor();
      if (series !== 'before')
        await page.waitForFunction(
          () => document.body.dataset.ready === 'true',
          {},
          { timeout: 30000 },
        );
      await page.waitForTimeout(450);
      await page.locator('#scrub').fill('480');
      movie = await recordBrowser(page, viewport, folder + '/' + name + '.mp4');
      start = movie.start;
      await log('Map and model ready');
      await sequence(page, log, movie);
      await page.screenshot({ path: folder + '/' + name + '.png' });
      await log('End');
    } catch (e) {
      issue = e.message;
      await page
        .screenshot({ path: folder + '/' + name + '-error.png' })
        .catch(() => {});
    }
    const frameTrace = await page
      .evaluate(() => ({
        originMs: performance.timeOrigin,
        frames: window.captureFrameTrace || [],
        motion: window.captureMotion || [],
      }))
      .catch(() => ({ frames: [] }));
    await writeFile(
      folder + '/' + name + '.frames.json',
      JSON.stringify({
        offsetFromClipMs: frameTrace.originMs - start,
        units: 'milliseconds, rAF interval during video capture',
        samples: frameTrace.frames,
        followed: frameTrace.motion,
      }),
    );
    if (movie) timedFrames = await movie.stop();
    await context.close();
    const record = {
      name,
      series,
      build,
      base,
      viewport,
      devicePixelRatio: 1,
      clock: 'Asia/Kuala_Lumpur',
      date: '2025-10-15',
      seed: 2025,
      runId: dataset?.runId,
      events,
      errors,
      issue,
      capture:
        'Clocked composited viewport screenshots, encoded at 25 fps. Source frame times retained. The mobile resize is shown over the previous desktop view.',
      capturedSourceFrames: timedFrames?.sourceFrames,
      sourceFrameTimesMs: timedFrames?.frameTimestampsMs,
      video: name + '.mp4',
    };
    await writeFile(
      folder + '/' + name + '.json',
      JSON.stringify(record, null, 2),
    );
    console.log(name, issue || 'recorded', errors.slice(0, 3));
  }
} finally {
  await browser.close();
}
