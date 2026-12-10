import { sitePath } from './paths.js';
import { pagesEdition } from './ui.js';
import {
  accessReport,
  coverageReport,
  growthReport,
  regionalReport,
  shareReport,
} from './analyses.js';
import {
  modal,
  button,
  escape as e,
  fetchJSON,
  num,
  short,
  info,
  icon,
} from './ui.js';
const pretty = (k) =>
  String(k)
    .replaceAll('_', ' ')
    .replace(/([a-z])([A-Z])/g, '$1 $2');
function details(obj) {
  if (obj == null) return '<span>Unavailable</span>';
  if (Array.isArray(obj))
    return obj.length
      ? '<ul class="report-list">' +
          obj
            .slice(0, 70)
            .map((item) => '<li>' + details(item) + '</li>')
            .join('') +
          '</ul>' +
          (obj.length > 70
            ? '<p class="fine">Showing 70 of ' +
              num(obj.length) +
              ' rows. The full regional JSON is available under Export.</p>'
            : '')
      : '<p>No rows.</p>';
  if (typeof obj === 'object')
    return (
      '<dl class="report-dl">' +
      Object.entries(obj)
        .filter(([k]) => !['coordinates', 'geometry', 'features'].includes(k))
        .map(([k, v]) => `<dt>${e(pretty(k))}</dt><dd>${details(v)}</dd>`)
        .join('') +
      '</dl>'
    );
  if (typeof obj === 'string' && /^https?:\/\//.test(obj)) {
    try {
      const url = new URL(obj);
      return `<a href="${e(url.href)}" target="_blank" rel="noreferrer">${e(url.hostname)} ↗</a>`;
    } catch {}
  }
  return e(typeof obj === 'number' ? num(obj, 3) : obj);
}
function facets(title, obj, open = false) {
  return `<details class="fold" ${open ? 'open' : ''}><summary>${e(title)}</summary>${details(obj)}</details>`;
}
const body = (x) => '<div class="dialog-body">' + x + '</div>';
export async function showDialog(action, s) {
  if (action === 'junction') {
    const { showJunction } = await import('./junction.js');
    await showJunction((point) => {
      document.querySelector('#dialog').close();
      s.city?.follow(null);
      s.city?.flyTo(point, 17.2);
    });
    return;
  }
  const r = s.active;
  if (action === 'native-studies') {
    const studies = await fetchJSON('/pages-data/native-checks.json');
    modal('Prepared MATSim studies', body('<p>These regional and higher-resolution jobs ran in MATSim. Download the desktop simulator to run a new native job. <a href="https://github.com/5hadowblaze/lintas-klang-valley#start-the-app">Desktop setup ↗</a></p>' +
      studies.map(study => facets(study.test + ' · ' + study.runId, study)).join('')));
    return;
  }
  if (action === 'about') {
    modal(
      'About Lintas',
      body(
        `<div class="about-brand"><img src="${sitePath('/mark.svg')}" alt=""><strong>Lintas</strong></div><p>An interactive mobility atlas for Greater Kuala Lumpur and the wider Klang Valley, including Kuala Langat.</p><p><a href="${sitePath('/review/')}">Watch the walkthroughs</a> · <a href="https://github.com/5hadowblaze/lintas-klang-valley">Source on GitHub</a> · <a href="${sitePath('/DATA-LICENSES.md')}">Data and recording credits</a></p><h3>Map & interface</h3><p>Cartography © OpenStreetMap contributors, Protomaps. Terrain by Mapterhorn. MapLibre GL JS, Three.js and deck.gl share the map view. DM Sans and Lucide provide the type and icons.</p><p>James Potter’s Zone One informed the pitched camera, animated services and station inspection.</p><p><a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> · <a href="https://protomaps.com" target="_blank" rel="noreferrer">Protomaps</a> · <a href="https://london.jamespotter.dev/" target="_blank" rel="noreferrer">Zone One</a></p><div class="action-pair">${button('sources', 'database', 'Source register', 'class="outline"')}${button('upstream', 'code', 'Software and licences', 'class="outline"')}</div>`,
      ),
    );
    return;
  }
  if (action === 'upstream') {
    const d = await fetchJSON('/data/upstream-reuse.json');
    modal(
      'Software and licences',
      body(
        d.packages
          .map((p) =>
            facets(p.stage, {
              ...p,
              repositories: d.repositories.filter((x) => x.stage === p.id),
            }),
          )
          .join(''),
      ),
    );
    return;
  }
  if (action === 'sources') {
    modal(
      'Source register',
      body('<p>Reading the prepared source register…</p>'),
    );
    const data = await fetchJSON('/data/sources.json');
    const rows = Array.isArray(data)
      ? data
      : data.sources || Object.values(data);
    modal(
      'Source register',
      body(
        rows
          .map((x) =>
            facets(x.title || x.name || x.dataset || x.id || 'Source', x),
          )
          .join(''),
      ),
    );
    return;
  }
  if (action === 'import') {
    modal(
      'Import scenario or evidence',
      body(
        `<p>Load a saved scenario JSON, or choose an evidence type and import its CSV or Parquet file. Data stays on this machine.</p><label class="field"><span>Evidence type</span><select id="import-kind">${Object.entries(
          {
            od: 'Person-journey OD',
            diary: 'Weighted travel diary',
            taxi_summary: 'Taxi fleet summary',
            walking_count: 'Walking counts',
            road_count: 'Road counts',
            transit_gate: 'Station gate trips',
          },
        )
          .map(([k, n]) => `<option value="${k}">${n}</option>`)
          .join(
            '',
          )}</select></label><p>OD and diary rows replace matching flows. Taxi summaries change waits and empty travel in their zone and period. Matched walking or gate counts marked training adjust local mode-choice odds. Other counts provide validation. Road residuals require a directed link and matching units.</p><div class="action-pair">${button('import-choose', 'upload', 'Choose file', 'class="primary"')}${button('evidence-template', 'download', 'CSV template', 'class="outline"')}</div><input type="file" id="import-file" accept=".csv,.parquet,.json" hidden>`,
      ),
    );
    return;
  }
  if (!r) {
    modal('Regional replay', body('<p>The model is still loading.</p>'));
    return;
  }
  if (action === 'export') {
    modal(
      'Export results',
      body(
        `<p><b>${e(r.scenario.id)}</b> · ${e(r.runId)}</p><div class="link-list">${[
          ['export-links', 'table', 'Link flows by period · CSV'],
          ['export-run', 'database', 'Full regional result · JSON'],
          [
            'export-people',
            'users',
            'Weighted households, tours and legs · ZIP',
          ],
          ['export-spec', 'git-branch', 'Reusable scenario · JSON'],
        ]
          .map(([a, i, n]) => button(a, i, n))
          .join('')}</div>`,
      ),
    );
    return;
  }
  if (action === 'shares') {
    shareReport(r);
    return;
  }
  if (action === 'region-detail' || action === 'zone-report') {
    regionalReport(r, action === 'zone-report' ? s.selected?.id : 'all');
    return;
  }
  if (action === 'access' || action === 'kajang-access') {
    accessReport(r, await fetchJSON('/diagnostics/r5-access.json'), action === 'kajang-access' ? 'kajang' : undefined);
    return;
  }
  if (action === 'engines') {
    const data = await fetchJSON('/api/v1/diagnostics');
    modal(
      'Engine diagnostics',
      body(
        '<p>Each output is identified by its own engine and scope.</p>' +
          facets(
            'Selected run · native road and transit',
            Object.fromEntries(
              Object.entries(r.engineProducts?.matsim || {}).filter(
                ([k]) => !['links', 'vehicleSegments', 'scenario'].includes(k),
              ),
            ),
            true,
          ) +
          Object.entries(data)
            .map(([k, v]) => facets(k, v))
            .join(''),
      ),
    );
    return;
  }
  if (action === 'audit') {
    coverageReport(
      r,
      await fetchJSON('/data/mode-coverage.json'),
      await fetchJSON('/diagnostics/validation.json'),
      await fetchJSON('/diagnostics/bus-holdout.json'),
    );
    return;
  }
  if (action === 'assumptions') {
    modal(
      'Model assumptions',
      body(
        `${facets('Run provenance', r.provenance, true)}${facets('Scenario inputs', r.scenario)}`,
      ),
    );
    return;
  }
  if (action === 'growth') {
    if (pagesEdition) {
      const {housingStudy} = await import('./pages-api.js');
      const product = await housingStudy(r.scenario);
      growthReport(r, {...product, studyLabel:'Prepared SILO study · '+product.scenario.id});
      return;
    }
    modal(
      'Housing and accessibility',
      body('<p id="housing-status">Queueing the four SILO housing cases…</p>'),
    );
    const line = document.getElementById('housing-status');
    try {
      let job = await fetchJSON('/api/v1/runs/' + r.runId + '/housing', {
        method: 'POST',
      });
      while (['queued', 'running'].includes(job.status)) {
        line.textContent =
          'SILO housing experiment · ' + job.status + ' · 2025–2035';
        await new Promise((resolve) => setTimeout(resolve, 650));
        job = await fetchJSON('/api/v1/jobs/' + job.jobId);
      }
      if (job.status !== 'complete')
        throw Error(job.error || 'SILO job failed');
      const product = await fetchJSON(job.resultUrl);
      if (line.isConnected && document.getElementById('dialog').open)
        growthReport(r, product);
    } catch (error) {
      line.textContent = error.message;
    }
    return;
  }
  if (action === 'observations') {
    const d = await fetchJSON('/api/v1/observations');
    modal(
      'Observed transport',
      body(
        `<p>${e(d.feed.message)}</p>${facets('Feed status', d.feed, true)}${facets('Observed rail gate and system totals', d.observedUsage)}${facets('All-vehicle road counts', d.roadCounts)}${button('sources', 'database', 'Browse source snapshots', 'class="outline"')}`,
      ),
    );
    return;
  }
}
