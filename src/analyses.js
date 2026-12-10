import { escape as e, num, short, select, modal } from './ui.js';
const name = (r, id) => r.zones.find((z) => z.id === id)?.name || id;
const pick = (id, label, values, value) =>
  `<label>${e(label)}${select(id, values, value)}</label>`;
const metrics = (rows) =>
  '<div class="metrics-grid">' +
  rows
    .map(([k, v]) => `<div><span>${e(k)}</span><b>${e(v)}</b></div>`)
    .join('') +
  '</div>';
const table = (headers, rows) =>
  `<div class="comparison-table-wrap"><table><thead><tr>${headers.map((k) => `<th>${e(k)}</th>`).join('')}</tr></thead><tbody>${rows.map((row) => '<tr>' + row.map((v) => `<td>${e(v)}</td>`).join('') + '</tr>').join('')}</tbody></table></div>`;
function live(title, draw) {
  modal(title, '<div class="dialog-body" id="live-report"></div>');
  const el = document.getElementById('live-report');
  const values = {};
  const redraw = () => {
    el.innerHTML = draw(values);
  };
  el.onchange = (event) => {
    if (event.target.id) {
      values[event.target.id] = event.target.value;
      redraw();
    }
  };
  redraw();
}
export function accessReport(r, data, origin = 'petaling-jaya') {
  live('Jobs and services within reach', (v) => {
    const o = v.area || origin,
      mode = v.travel || 'public transport',
      minutes = v.threshold || '45',
      opportunity = v.opportunity || 'jobs',
      attr = opportunity + minutes;
    const find = (c) =>
      data[c]?.access.find((row) => row.origin === o && row.mode === mode)?.[
        attr
      ];
    const base = find('baseline'),
      scenario = find('scenario');
    const rows = data.baseline.od
      .filter((row) => row.origin === o && row.mode === mode)
      .map((row) => {
        const sc = data.scenario?.od.find(
          (k) =>
            k.origin === o &&
            k.destination === row.destination &&
            k.mode === mode,
        );
        return [
          name(r, row.destination),
          row.travel_time_p50 == null
            ? 'Over 120 min or disconnected'
            : num(row.travel_time_p50) + ' min',
          sc?.travel_time_p50 == null ? '—' : num(sc.travel_time_p50) + ' min',
        ];
      });
    return `<p>R5 accessibility preview · weekday schedule proxy, 9 Dec 2026, 08:00–08:30 MYT.</p><div class="report-pick">${pick(
      'area',
      'Origin',
      r.zones.map((z) => [z.id, z.name]),
      o,
    )}${pick(
      'travel',
      'Mode',
      ['walking', 'cycling', 'public transport'].map((x) => [x, x]),
      mode,
    )}${pick(
      'opportunity',
      'Opportunity',
      [
        ['jobs', 'Jobs'],
        ['school', 'Schools'],
        ['clinic', 'Clinics'],
        ['hospital', 'Hospitals'],
      ],
      opportunity,
    )}${pick(
      'threshold',
      'Maximum time',
      [30, 45, 60].map((x) => [x, x + ' min']),
      minutes,
    )}</div>${metrics([
      ['Baseline reachable', num(base)],
      ['Double Kajang feeder', num(scenario)],
    ])}${table(['Destination', 'Baseline median', 'Double feeder'], rows)}<p class="fine">Schools, clinics and hospitals are routed to mapped 1 Jan 2025 OpenStreetMap sites. Each site contributes one opportunity. Jobs are allocated to one point per reporting zone. A journey within its own zone has a zero centroid travel time. This coarseness can substantially overstate local access.</p>`;
  });
}
export function growthReport(r, product) {
  live('Housing and accessibility', (v) => {
    const year = Number(v.horizon || 2030),
      band = v.assumption || 'central',
      area = v.area || 'kajang',
      selected = v.case || 'both';
    const match = (x) => x.year === year && x.assumption === band;
    const rows = product.growth.filter((x) => match(x) && x.zone === area);
    const annual = product.annual.find((x) => match(x) && x.case === selected);
    const groups = product.groups.filter(
      (x) => match(x) && x.case === selected,
    );
    const cases = {
      baseline: 'Baseline',
      transport: 'Transport only',
      rezoning: 'Rezoning only',
      both: 'Combined',
    };
    const groupNames = {
      lowerNoCar: 'Lower income · no car',
      lowerCar: 'Lower income · car',
      middleNoCar: 'Middle income · no car',
      middleCar: 'Middle income · car',
      higherNoCar: 'Higher income · no car',
      higherCar: 'Higher income · car',
    };
    return `<p>${e(product.engine)} · ${e(product.runId)}<br>${product.studyLabel ? e(product.studyLabel) : 'Transport run '+e(product.transportRunId)}</p>
   <div class="report-pick">${pick(
     'area',
     'Area',
     r.zones.map((z) => [z.id, z.name]),
     area,
   )}${pick(
     'horizon',
     'Horizon',
     [
       [2025, '2025'],
       [2030, '2030 · +5 years'],
       [2035, '2035 · +10 years'],
     ],
     year,
   )}${pick(
     'assumption',
     'Response',
     ['low', 'central', 'high'].map((k) => [k, k]),
     band,
   )}</div>
   ${table(
     [
       'Case',
       'Residents',
       'Occupied dwellings',
       'Residents/km²',
       'Jobs ≤45 min · no car',
     ],
     rows.map((x) => [
       cases[x.case],
       num(x.population),
       num(x.occupiedDwellings),
       num(x.residentsPerKm2),
       num(x.jobs45),
     ]),
   )}
   <h3>Regional outcomes</h3><div class="report-pick">${pick('case', 'Case', Object.entries(cases), selected)}</div>
   ${metrics([
     ['Resident households', num(annual.households)],
     ['Unhoused households', num(annual.unhousedHouseholds)],
     ['Standing dwellings', num(annual.standingDwellings)],
     ['Annual completions', num(annual.completions)],
   ])}
   ${table(
     ['Household group', 'Households', 'Mean jobs ≤45 min'],
     groups.map((x) => [
       groupNames[x.group],
       num(x.households),
       num(x.meanReachableJobs45),
     ]),
   )}
   <h3>Representative weekday</h3>${table(
     ['Primary mode', 'Person journeys'],
     Object.entries(annual.dailyPersonJourneysByMode).map(([k, n]) => [
       k.replaceAll('_', ' '),
       num(n),
     ]),
   )}
   <details class="fold"><summary>Housing inputs and limitations</summary><p>${e(product.limits)}</p></details>`;
  });
}
export function regionalReport(r, initialArea = 'all') {
  live('Regional results', (v) => {
    const scope = v.area || initialArea,
      per = v.period || 'daily',
      zones = r.zones.filter(
        (z) => scope === 'all' || (scope === 'core' ? z.core : z.id === scope),
      ),
      ids = new Set(zones.map((z) => z.id));
    const activeMode = v.originMode || 'all',
      modes = [...new Set(r.od.map((x) => x.mode))];
    const trips = r.od.filter(
      (x) =>
        ids.has(x.origin) &&
        (per === 'daily' || x.period === per) &&
        (activeMode === 'all' || x.mode === activeMode),
    );
    const sum = (arr) => arr.reduce((a, b) => a + b.journeys, 0);
    const dest = r.zones
      .map((z) => [z.name, sum(trips.filter((x) => x.destination === z.id))])
      .sort((a, b) => b[1] - a[1]);
    const hours = { am: 3, pm: 3, offpeak: 18 };
    const sumMetric = (key) =>
      zones.reduce(
        (v, z) =>
          v +
          Object.entries(z.periods)
            .filter(([k]) => per === 'daily' || k === per)
            .reduce((t, [, p]) => t + (p[key] || 0), 0),
        0,
      );
    const goods = r.freight.filter(
      (x) => ids.has(x.origin) && (per === 'daily' || x.period === per),
    );
    const localEmptyKm = r.links
      .filter((l) => ids.has(l.origin))
      .reduce(
        (n, l) =>
          n +
          Object.entries(l.periods)
            .filter(([k]) => per === 'daily' || k === per)
            .reduce(
              (v, [k, p]) => v + (p.byClass.emptyTaxi || 0) * hours[k] * l.km,
              0,
            ),
        0,
      );
    const p =
      scope === 'all'
        ? per === 'daily'
          ? r.summary
          : r.periods[per]
        : {
            ...Object.fromEntries(
              [
                'passengerKm',
                'vehicleKm',
                'walkingMinutes',
                'cyclingMinutes',
                'taxiPickups',
                'transitBoardings',
                'waitingMinutes',
                'transferBoardings',
              ].map((k) => [k, sumMetric(k)]),
            ),
            freightTonnes: goods.reduce((n, row) => n + row.tonnes, 0),
            freightTonneKm: goods.reduce((n, row) => n + row.tonneKm, 0),
            taxiEmptyKm: localEmptyKm,
          };
    const z = zones.length === 1 ? zones[0] : null;
    const access = z?.access?.[per === 'daily' ? 'am' : per] || {};
    return `<div class="report-pick">${pick('area', 'Origins', [['all', 'Whole region'], ['core', 'Ten-authority core'], ...r.zones.map((z) => [z.id, z.name])], scope)}${pick('originMode', 'OD mode', [['all', 'All modes'], ...modes.map((m) => [m, m.replaceAll('_', ' ')])], activeMode)}${pick(
      'period',
      'Period',
      [
        ['daily', 'All day'],
        ['am', 'Morning peak'],
        ['pm', 'Evening peak'],
        ['offpeak', 'Off-peak'],
      ],
      per,
    )}</div>${metrics([
      ['Origin journeys', num(sum(trips))],
      ['Residents', num(zones.reduce((a, b) => a + b.population, 0))],
      [
        'Within the same zone',
        num(sum(trips.filter((x) => x.origin === x.destination))),
      ],
      [
        'Cross-zone journeys',
        num(sum(trips.filter((x) => x.origin !== x.destination))),
      ],
    ])}${table(
      ['Destination', 'Modelled journeys'],
      dest.map(([n, v]) => [n, num(v)]),
    )}${
      z
        ? '<h3>Jobs within reach · ' +
          (per === 'daily' ? 'morning peak' : per) +
          '</h3>' +
          table(
            ['Mode or household', '30 min', '45 min', '60 min'],
            Object.entries(access).map(([k, v]) => [
              k.replaceAll('_', ' '),
              num(v['30']),
              num(v['45']),
              num(v['60']),
            ]),
          )
        : ''
    }${
      '<h3>All modes · selected area</h3>' +
      metrics([
        ['Freight tonnes', num(p.freightTonnes)],
        ['Freight tonne-km', short(p.freightTonneKm)],
        ['Passenger-km', short(p.passengerKm)],
        ['Road vehicle-km', short(p.vehicleKm)],
        ['Walking minutes', short(p.walkingMinutes)],
        ['Cycling minutes', short(p.cyclingMinutes)],
        ['Taxi pickups', num(p.taxiPickups)],
        ['Empty taxi km · link origin', num(p.taxiEmptyKm)],
        ['Boardings', num(p.transitBoardings)],
        ['Transfer boardings', num(p.transferBoardings)],
        ['Waiting minutes', short(p.waitingMinutes)],
      ])
    }<p class="fine">Origins are filtered against the selected boundary. Trips may cross its edge.</p>`;
  });
}
export function shareReport(r) {
  live('Journey, leg and distance shares', (v) => {
    const key = v.basis || 'modeShares',
      items = r[key] || [];
    return `<div class="report-pick">${pick(
      'basis',
      'Measure',
      [
        ['modeShares', 'Whole journeys'],
        ['legShares', 'Legs'],
        ['distanceShares', 'Passenger distance'],
      ],
      key,
    )}</div>${table(
      ['Mode', 'Amount', 'Share'],
      items.map((x) => [
        x.mode,
        num(
          x.journeys ??
            x.legs ??
            x.passengerKm ??
            x.personKm ??
            x.km ??
            x.value,
        ),
        num(100 * x.share, 2) + '%',
      ]),
    )}<p class="fine">${e(r.provenance.primaryModeRule || 'Primary mode is the mode of the main activity-to-activity journey. Access and transfer legs are also counted separately.')}</p>`;
  });
}

export function coverageReport(r, inventory, diagnostic, bus) {
  live('Coverage and validation', (v) => {
    const z = v.area || 'kajang',
      period = v.period || 'am',
      a = r.audit.find((row) => row.zone === z);
    const rows = inventory.rows.filter(
      (row) => row.zone === z && row.period === period,
    );
    const imported = (r.importedEvidence || []).flatMap((ds) =>
      (ds.checks || []).map((row) => [
        ds.kind,
        row.site,
        row.status || row.unit,
        row.residual == null ? (row.oddsFactor ?? '—') : num(row.residual, 2),
      ]),
    );
    const rail = diagnostic.holdout;
    return `<p>${e(r.runId)} · ${num(r.zones.length)} reporting zones</p>
     <div class="report-pick">${pick(
       'area',
       'Jurisdiction',
       r.zones.map((z) => [z.id, z.name]),
       z,
     )}${pick(
       'period',
       'Period',
       [
         ['am', 'Morning peak'],
         ['pm', 'Evening peak'],
         ['offpeak', 'Off-peak'],
       ],
       period,
     )}</div>
     ${metrics([
       ['Residents', num(a.residents)],
       ['Estimated jobs', num(a.jobs)],
       ['Area', num(a.areaKm2, 1) + ' km²'],
       ['Outgoing road links', num(a.outgoingLinks)],
       ['Within-zone journeys', num(a.intrazonalJourneys)],
       ['Cross-zone departures', num(a.crossZonalDepartures)],
     ])}
     ${table(
       ['Mode', 'Infrastructure / service', 'Mapped ways', 'Scheduled stops'],
       rows.map((x) => [
         x.mode,
         x.availability,
         x.mappedWays == null ? '—' : num(x.mappedWays),
         x.scheduledStops == null ? '—' : num(x.scheduledStops),
       ]),
     )}
     <h3>Held-out rail gate pairs</h3>${table(
       ['Measure', 'Value'],
       Object.entries(rail).map(([k, v]) => [
         k,
         typeof v === 'number' ? num(v, 2) : v,
       ]),
     )}
     <h3>Held-out bus passages</h3>${table(
       ['Measure', 'Value'],
       Object.entries(bus.overall).map(([k, v]) => [
         k,
         typeof v === 'number' ? num(v, 2) : v,
       ]),
     )}<p class="fine">Published proxy schedule against 15 Oct 2025 GPS passages. See Engine diagnostics for route and authority breakdowns.</p>
     <p class="fine">${e(diagnostic.roadCoverage)}</p>
     ${imported.length ? '<h3>Local evidence checks</h3>' + table(['Type', 'Site', 'Result', 'Residual or odds factor'], imported) : ''}
     <p class="fine">${e(inventory.method)}</p>`;
  });
}
