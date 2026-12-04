import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { existsSync } from 'node:fs';

const run = promisify(execFile);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/** Capture the same composited viewport as a browser screenshot, including playback controls. */
export async function recordBrowser(page, viewport, pathOut) {
  const folder = await mkdtemp(path.join(os.tmpdir(), 'lintas-film-'));
  const frames = [];
  let active = true, suspended = false, inFlight;
  async function frame() {
    const before = Date.now();
    const data = await page.screenshot({
      type: 'jpeg',
      quality: 86,
      scale: 'css',
      animations: 'allow',
      caret: 'initial',
      timeout: 5000,
    });
    const after = Date.now();
    const file = String(frames.length).padStart(5, '0') + '.jpg';
    frames.push({ file, ms: (before + after) / 2 });
    await writeFile(path.join(folder, file), data);
  }
  await frame();
  const start = frames[0].ms;
  const loop = (async () => {
    while (active) {
      if (suspended) { await sleep(10); continue; }
      const next = Date.now();
      inFlight = frame();
      await inFlight;
      inFlight = null;
      await sleep(Math.max(0, 40 - (Date.now() - next)));
    }
  })();
  return {
    start,
    async resize(size) {
      // A concurrent screenshot can restore an old emulated viewport in Chrome.
      // Finish capture before changing it, then verify layout before resuming.
      suspended = true;
      try {
        await inFlight;
        await page.setViewportSize(size);
        await page.waitForFunction(({width,height}) => {
          const mobile = matchMedia('(max-width:760px)').matches;
          const host = document.querySelector('#map-main');
          return innerWidth === width && innerHeight === height &&
            mobile === (width <= 760) && host &&
            (mobile ? host.clientWidth === width : host.clientWidth > 760);
        }, size);
        await page.waitForTimeout(300);
      } finally { suspended = false; }
    },
    async stop() {
      active = false;
      await loop;
      const end = Date.now();
      const spec = {
        frames: frames.map((f) => ({ ...f, ms: f.ms - start })),
        viewport,
        endMs: end - start,
      };
      await writeFile(path.join(folder, 'capture.json'), JSON.stringify(spec));
      const python = existsSync('.cache/transport/bin/python')
        ? '.cache/transport/bin/python'
        : 'python3';
      await run(python, ['scripts/encode_capture.py', folder, pathOut]);
      await rm(folder, { recursive: true });
      return {
        sourceFrames: frames.length,
        durationSeconds: (end - start) / 1000,
        frameTimestampsMs: spec.frames.map((f) => Math.round(f.ms)),
      };
    },
  };
}
