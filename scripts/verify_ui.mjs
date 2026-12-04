import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import { writeFile, mkdir } from 'node:fs/promises';
const base = process.env.LINTAS_URL || 'http://127.0.0.1:8765',
  browser = await chromium.launch({ channel: 'chrome', headless: true }),
  p = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const checks = [],
  errors = [];
p.on('pageerror', (e) => errors.push(e.message));
const act = (id) =>
  p
    .locator('button[data-action="' + id + '"]:visible')
    .first()
    .click();
const status = () => p.evaluate(() => window.lintasDiagnostics());
const note = (name, detail) => checks.push({ name, detail });
function checkCamera(state) {
  for (const k of ['zoom', 'bearing', 'pitch', 'elevation'])
    assert.ok(Math.abs(state.camera[k] - state.otherCamera[k]) < 0.025, k);
  for (const [i,n] of state.camera.center.entries())
    assert.ok(Math.abs(n - state.otherCamera.center[i]) < 0.00001);
}
try {
  await p.goto(base);
  await p.waitForFunction(
    () => document.body.dataset.ready === 'true',
    {},
    { timeout: 25000 },
  );
  const baseline = await status();
  assert.match(baseline.runId, /^KV-/);
  note('cold launch', baseline.runId);
  await p.screenshot({ path: 'output/playwright/region.png' });
  await p.locator('#place-search').fill('KLCC /');
  await p.locator('#matches button').first().click();
  await p.waitForTimeout(1900);
  await p.screenshot({ path: 'output/playwright/klcc.png' });
  assert.ok((await status()).camera.zoom > 14);
  await act('reset');
  await p.waitForTimeout(1150);
  await act('toggle-layers');
  await p.locator('[data-layer="density"]').check();
  await p.locator('[data-layer="flows"]').check();
  await p.waitForTimeout(500);
  await p.screenshot({ path: 'output/playwright/flows.png' });
  await act('toggle-layers');
  note('density, OD, regional reset', 'Visible layers toggled');
  await p.locator('button[data-nav="scenarios"]').click();
  await p.getByRole('button', { name: 'Run scenario', exact: true }).click();
  await p.getByText('Compared with baseline', { exact: true }).waitFor();
  await act('toggle-compare');
  await p.waitForFunction(() => window.lintasDiagnostics().compare);
  await act('orbit');
  await p.waitForTimeout(1200);
  const v = await status();
  checkCamera(v);
  note('locked camera', v.camera);
  await act('inspect-change');
  await p.waitForTimeout(1500);
  const selected = await status();
  checkCamera(selected);
  await p.locator('#scrub').fill('1020');
  await p.waitForTimeout(350);
  checkCamera(await status());
  await p.locator('#scrub').fill('480');
  await p.waitForTimeout(350);
  checkCamera(await status());
  assert.match(await p.locator('#selection').innerText(), /representative corridor/);
  const run = await (
    await p.request.get(base + '/api/v1/runs/' + selected.scenarioId)
  ).json();
  const data = await (
    await p.request.get(
      base +
        '/api/v1/runs/' +
        run.runId +
        '/links.csv?engine=' +
        selected.roadEngine,
    )
  ).text();
  const header = data.split('\n')[0].trim().split(','),
    rows = data
      .trim()
      .split('\n')
      .slice(1)
      .map((x) => x.trim().split(','));
  const row = rows.find(
    (x) =>
      x[header.indexOf('linkId')] === selected.selection &&
      x[header.indexOf('period')] === selected.period,
  );
  assert.ok(row);
  assert.notEqual(Number(row[header.indexOf('changeVehiclesPerHour')]), 0);
  const n = Number(row[header.indexOf('vehiclesPerHour')]);
  assert.ok(
    (await p.locator('#selection').innerText()).includes(
      n.toLocaleString('en-GB', { maximumFractionDigits: 1 }) + ' veh/h',
    ),
  );
  for (const [label, field] of [
    ['Baseline', 'baselineVehiclesPerHour'],
    ['Scenario', 'vehiclesPerHour'],
    ['Scenario − baseline', 'changeVehiclesPerHour'],
  ]) {
    const shown = await p
      .locator('#selection .stat-list > div')
      .filter({ has: p.getByText(label, { exact: true }) })
      .locator('b')
      .innerText();
    assert.equal(
      shown,
      Number(row[header.indexOf(field)]).toLocaleString('en-GB', {
        maximumFractionDigits: 1,
      }) + ' veh/h',
    );
  }
  note('clicked link equals exact exported result', {
    runId: run.runId,
    engine: selected.roadEngine,
    linkId: selected.selection,
    period: selected.period,
    flow: n,
    delta: Number(row[header.indexOf('changeVehiclesPerHour')]),
  });
  await p.screenshot({ path: 'output/playwright/compare.png' });
  await act('growth');
  await p.locator('dialog #horizon').waitFor({ timeout: 120000 });
  await p.locator('#horizon').selectOption('2035');
  await p.locator('#case').selectOption('transport');
  assert.ok(
    (await p.locator('dialog').innerText()).includes('Unhoused households'),
  );
  note(
    'native SILO housing and income groups',
    await p.locator('dialog p').first().innerText(),
  );
  await act('close-dialog');
  await act('save');
  await act('reset-scenario');
  await p.locator('[data-saved="0"]').click();
  await p.getByText('Compared with baseline', { exact: true }).waitFor();
  assert.equal((await status()).runId, run.runId);
  note('save and reload', run.runId);
  await act('import');
  await p.locator('#import-kind').selectOption('taxi_summary');
  await p
    .locator('#import-file')
    .setInputFiles('sources/templates/taxi_summary.csv');
  await p.waitForFunction(() => !document.querySelector('#dialog').open);
  const imp = await status();
  assert.notEqual(imp.runId, run.runId);
  const rr = await (
    await p.request.get(base + '/api/v1/runs/' + imp.runId)
  ).json();
  assert.equal(rr.importedEvidence[0].kind, 'taxi_summary');
  note('local fleet import', rr.importedEvidence[0].id);
  await p.locator('button[data-nav="evidence"]').click();
  await act('sources');
  await p.locator('dialog .fold').first().waitFor();
  assert.ok((await p.locator('dialog .fold').count()) >= 35);
  await act('close-dialog');
  await act('access');
  await p.locator('#travel').selectOption('cycling');
  await p.locator('#threshold').selectOption('60');
  assert.ok((await p.locator('dialog table tr').count()) >= 11);
  await act('close-dialog');
  await act('observations');
  await p.locator('dialog .fold').first().waitFor();
  assert.ok((await p.locator('dialog').innerText()).includes('Archived'));
  await act('close-dialog');
  await p.setViewportSize({ width: 390, height: 844 });
  if (!(await p.locator('body.panel-open').count())) await act('panel');
  await p.waitForTimeout(150);
  const overflow = await p.evaluate(
    () => document.documentElement.scrollWidth > innerWidth,
  );
  assert.ok(!overflow);
  await p.screenshot({ path: 'output/playwright/mobile.png' });
  note('mobile', '390 × 844; no horizontal overflow');
  assert.deepEqual(errors, []);
  console.log(JSON.stringify(checks));
} finally {
  await mkdir('output/playwright', { recursive: true });
  await writeFile(
    'output/playwright/ui-checks.json',
    JSON.stringify({ checks, errors }, null, 2),
  );
  await browser.close();
}
