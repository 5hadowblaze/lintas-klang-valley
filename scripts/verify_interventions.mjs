import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { mkdir, writeFile } from 'node:fs/promises';

const base = process.env.LINTAS_URL || 'http://127.0.0.1:8765';
const browser = await chromium.launch({ channel: 'chrome', headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const outcomes = [];
const errors = [];
page.on('pageerror', (error) => errors.push(error.message));
const action = (id) =>
  page
    .locator('button[data-action="' + id + '"]:visible')
    .first()
    .click();
const diagnostic = () => page.evaluate(() => window.lintasDiagnostics());
async function clock(id) {
  await action('clock-mode');
  await page.locator('[data-clock="' + id + '"]').click();
}
try {
  await page.goto(base);
  await page.waitForFunction(() => document.body.dataset.ready === 'true');
  await clock('history');
  await page.getByText(/Archived bus GPS · 15 Oct 2025/).waitFor();
  const history = await diagnostic();
  assert.ok(history.map.observedVehicles > 0);
  await page.locator('#scrub').fill('483');
  await page.locator('#scrub').fill('481');
  assert.ok((await diagnostic()).map.observedVehicles > 0);
  outcomes.push(['Archive forward and reverse', history.map.observedVehicles]);
  await clock('observed');
  await page.getByText(/Archived bus GPS ·.*MYT/).waitFor();
  await page.route('**/api/v1/observations/buses?online=true', (route) =>
    route.abort('internetdisconnected'),
  );
  const prior = (await diagnostic()).map.observedVehicles;
  await clock('refresh');
  await page.getByText(/Feed interrupted · last available positions/).waitFor();
  assert.equal((await diagnostic()).map.observedVehicles, prior);
  outcomes.push(['Feed outage retained observations', prior]);
  await clock('baseline');
  await page.locator('button[data-nav="scenarios"]').click();
  await page.locator('#place-search').fill('KLCC /');
  await page.locator('#matches button').first().click();
  await page.waitForTimeout(1700);
  await page.locator('#edit-type').selectOption('feeder_route');
  await page.locator('#edit-zone').selectOption('kuala-lumpur');
  await page.locator('#edit-type').selectOption('feeder_route');
  await action('draw');
  await action('view');
  await page.waitForTimeout(750);
  const box = await page.locator('#map-main').boundingBox();
  for (const [x, y] of [
    [0.44, 0.5],
    [0.52, 0.5],
  ])
    await page.mouse.click(box.x + box.width * x, box.y + box.height * y);
  await action('finish-draw');
  await page.getByRole('button', { name: 'Redraw geometry' }).waitFor();
  const draw = (await diagnostic()).drawing;
  assert.equal(draw.type, 'LineString');
  assert.ok(draw.coordinates >= 2);
  outcomes.push(['Feeder matched on directed streets', draw.coordinates]);
  await page.getByRole('button', { name: 'Run scenario', exact: true }).click();
  await page.getByText('Compared with baseline').waitFor();
  const route = await diagnostic();
  outcomes.push(['Drawn feeder run', route.runId]);
  await page.locator('#edit-type').selectOption('rezoning');
  await action('draw');
  for (const [x, y] of [
    [0.56, 0.5],
    [0.63, 0.54],
    [0.54, 0.61],
  ])
    await page.mouse.click(box.x + box.width * x, box.y + box.height * y);
  await action('finish-draw');
  await page.getByRole('button', { name: 'Redraw geometry' }).waitFor();
  assert.equal((await diagnostic()).drawing.type, 'Polygon');
  await page.locator('#edit-year').selectOption('2030');
  await page.getByRole('button', { name: 'Run scenario', exact: true }).click();
  await page.waitForFunction(
    (id) => window.lintasDiagnostics().runId !== id,
    route.runId,
    { timeout: 120000 },
  );
  const horizon = await diagnostic(),
    get = async (id) =>
      (await page.request.get(base + '/api/v1/runs/' + id)).json();
  const scenario = await get(horizon.runId),
    reference = await get(scenario.comparisonRunId);
  assert.equal(scenario.landUseSource.year, 2030);
  assert.equal(reference.landUseSource.year, 2030);
  assert.equal(reference.validation.population, scenario.validation.population);
  outcomes.push([
    'Matched 2030 housing controls',
    scenario.runId,
    reference.runId,
    scenario.validation.population,
  ]);
  assert.deepEqual(errors, []);
} finally {
  await mkdir('output/playwright', { recursive: true });
  await writeFile(
    'output/playwright/interventions.json',
    JSON.stringify({ outcomes, errors }, null, 2),
  );
  await page
    .screenshot({ path: 'output/playwright/intervention.png' })
    .catch(() => {});
  await browser.close();
}
