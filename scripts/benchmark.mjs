import { chromium } from 'playwright';
import { execFileSync } from 'node:child_process';
import { writeFile, mkdir } from 'node:fs/promises';
import os from 'node:os';
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const width = 1920,
  height = 1080;
const cdp = await browser.newBrowserCDPSession();
async function browserResidentBytes() {
  try {
    const { processInfo } = await cdp.send('SystemInfo.getProcessInfo');
    const pids = processInfo.map((p) => p.id).filter(Number.isInteger);
    const raw = execFileSync('ps', ['-o', 'rss=', '-p', pids.join(',')], {
      encoding: 'utf8',
    });
    return raw
      .trim()
      .split(/\s+/)
      .reduce((n, k) => n + Number(k) * 1024, 0);
  } catch {
    return null;
  }
}
const page = await browser.newPage({
  viewport: { width, height },
  deviceScaleFactor: 1,
});
try {
  const start = Date.now();
  await page.goto(process.env.LINTAS_URL || 'http://127.0.0.1:8765');
  await page.waitForFunction(
    () => document.body.dataset.ready === 'true',
    {},
    { timeout: 25000 },
  );
  const cold = Date.now() - start;
  const renderer = await page.evaluate(() => {
    const gl = document
      .querySelector('.maplibregl-canvas')
      .getContext('webgl2');
    const ex = gl.getExtension('WEBGL_debug_renderer_info');
    return ex
      ? gl.getParameter(ex.UNMASKED_RENDERER_WEBGL)
      : gl.getParameter(gl.RENDERER);
  });
  const results = [];
  for (const loc of ['Klang Valley', 'KLCC / Petronas', 'Port Klang']) {
    if (loc !== 'Klang Valley') {
      await page.locator('#place-search').fill(loc);
      await page.locator('#matches button').first().click();
      await page.waitForTimeout(1800);
      await page.locator('[data-action="close-selection"]').click();
    }
    await page.waitForTimeout(750);
    await page.evaluate(() => {
      const arr = [],
        renders = [];
      let active = true,
        last = -1;
      const tick = (t) => {
        arr.push(t);
        const m = window.lintasDiagnostics().map;
        if (m && m.totalRenderedFrames !== last) {
          last = m.totalRenderedFrames;
          renders.push(m.lastRenderMs);
        }
        if (active) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
      window.endTiming = () => {
        active = false;
        return {
          arr,
          renders,
          map: window.lintasDiagnostics().map,
          camera: window.lintasDiagnostics().camera,
          heap: performance.memory?.usedJSHeapSize ?? null,
        };
      };
    });
    const box = await page.locator('#map-main').boundingBox();
    const x = box.x + box.width * 0.57,
      y = box.y + box.height * 0.5;
    await page.mouse.move(x, y);
    await page.mouse.down();
    for (let i = 1; i <= 85; i++) {
      await page.mouse.move(x - i * 3.5, y + 40 * Math.sin(i / 25));
      await page.waitForTimeout(23);
    }
    await page.mouse.up();
    const raw = await page.evaluate(() => window.endTiming());
    const stats = (times) => {
      const ds = times
          .slice(1)
          .map((t, i) => t - times[i])
          .filter((v) => v > 0),
        sorted = ds.slice().sort((a, b) => a - b);
      return {
        frames: times.length,
        meanFps: (ds.length * 1000) / ds.reduce((a, b) => a + b, 0),
        p95ms: sorted[Math.ceil(sorted.length * 0.95) - 1],
        worstMs: sorted.at(-1),
        intervalsMs: ds.map((d) => +d.toFixed(2)),
      };
    };
    results.push({
      scene: loc,
      raf: stats(raw.arr),
      mapRendered: stats(raw.renders),
      loadedTiles: raw.map.loadedTiles,
      browserResidentBytes: await browserResidentBytes(),
      jsHeapBytes: raw.heap,
      camera: raw.camera,
      sampledActors: raw.map.activeActors,
    });
  }
  await mkdir('evidence', { recursive: true });
  const report = {
    build: execFileSync('git', ['rev-parse', 'HEAD'], {
      encoding: 'utf8',
    }).trim(),
    viewport: [width, height],
    devicePixelRatio: 1,
    browser: browser.version(),
    renderer,
    cpu: os.cpus()[0].model,
    memoryBytes: os.totalmem(),
    os: os.type() + ' ' + os.release(),
    coldReadyMs: cold,
    method:
      'Cold browser context to model/map ready. Real drag with no video encoder. Native MapLibre render timestamps and requestAnimationFrame measured separately. RSS sums Chrome process resident sets and can count shared pages more than once. The JVM and server are separate processes.',
    results,
  };
  await writeFile(
    'evidence/frame-pacing.json',
    JSON.stringify(report, null, 2),
  );
  console.log(
    JSON.stringify({
      cold,
      renderer,
      scenes: results.map((r) => [
        r.scene,
        r.raf.meanFps,
        r.mapRendered.meanFps,
        r.mapRendered.p95ms,
        r.loadedTiles,
      ]),
    }),
  );
} finally {
  await browser.close();
}
