import { peopleInspector } from './people-view.js';
import { pagesEdition } from './ui.js';
import {
  icon,
  escape as e,
  num,
  short,
  periods,
  info,
  modeGroup,
  button,
  iconButton,
  label,
  select,
  layerInfo,
  time,
} from './ui.js';
export const edits = {
  feeder_frequency: ['Feeder frequency', 2, 0.25, 6, 0.25, '× current service'],
  bus_lane: ['Bus priority lane', 1, 0, 1, 0.1, 'share of intervention'],
  rail_frequency: ['Rail frequency', 2, 0.25, 6, 0.25, '× current service'],
  toll: ['Road toll', 2, -5, 10, 0.5, 'RM change'],
  parking: ['Parking charge', 2, -5, 15, 0.5, 'RM change'],
  new_station: ['New station', 1, 0, 1, 1, 'enabled'],
  crossing: ['Pedestrian crossing', 1, 0, 1, 1, 'enabled'],
  step_free: ['Step-free entrance', 1, 0, 1, 1, 'enabled'],
  cycle_route: ['Connected cycle route', 1, 0, 1, 1, 'enabled'],
  taxi_pickup: ['Taxi pickup zone', 1, 0, 1, 1, 'enabled'],
  feeder_route: ['Draw a feeder route', 1, 0, 1, 1, 'enabled'],
  rail_extension: ['Draw a rail extension', 1, 0, 1, 1, 'enabled'],
  rezoning: [
    'Station-area housing',
    0.25,
    0,
    1,
    0.05,
    'additional dwelling capacity',
  ],
  close_road: ['Close a road', 1, 0, 1, 1, 'enabled'],
};
const zopts = (s) => (s.baseline?.zones || []).map((z) => [z.id, z.name]);
function title(s, heading, sub) {
  return `<div class="panel-heading"><div class="context-line"><i class="locator"></i>Greater Kuala Lumpur</div><h1>${heading}</h1><p>${sub}</p></div>`;
}
const tab = (id, n, s, ic) =>
  `<button data-tab="${id}" class="${s.tab === id ? 'selected' : ''}">${icon(ic, 15)}${n}</button>`;
const section = (heading, body, right = '') =>
  `<section class="group"><div class="group-head"><h3>${heading}</h3>${right}</div>${body}</section>`;
export function layerRows(s) {
  return Object.entries(layerInfo)
    .map(
      ([id, [name, ic, color]]) =>
        `<label class="layer-row"><span>${icon(ic, 17)}${name}</span><input type="checkbox" data-layer="${id}" ${s.layers[id] ? 'checked' : ''}></label>`,
    )
    .join('');
}
function overview(s) {
  const r = s.active,
    key = s.reportPeriod,
    p = key === 'daily' ? r?.summary : r?.periods?.[key];
  const grouped = {};
  for (const row of (key === 'daily'
    ? r?.modeShares
    : r?.od?.filter((x) => x.period === key)) || []) {
    const k = modeGroup(row.mode);
    grouped[k] = (grouped[k] || 0) + row.journeys;
  }
  const modes = Object.entries(grouped).sort((a, b) => b[1] - a[1]),
    total = modes.reduce((a, b) => a + b[1], 0);
  return `${section(
    'Regional overview',
    `<div class="headline-metric"><span>Person journeys</span><strong>${short(p?.personJourneys)}</strong></div><div class="pair"><div><span>${icon('clock-3', 14)} Mean travel time</span><strong>${num(p?.meanMinutes, 1)} <small>min</small></strong></div><div><span>${icon('train-front', 14)} Boardings</span><strong>${short(p?.transitBoardings)}</strong></div></div>`,
    select(
      'report-period',
      Object.entries(periods).map(([k, v]) => [k, v]),
      key,
    ),
  )}
 ${section(
   'Journey mode share',
   `<div class="share-bar" role="img" aria-label="Share of modelled journeys by primary mode">${modes.map(([k, v]) => `<i style="width:${(100 * v) / total}%;background:${info(k)[2]}"></i>`).join('')}</div><div class="mode-rows">${modes
     .slice(0, 6)
     .map(
       ([k, v]) =>
         `<div><span><i style="--c:${info(k)[2]}"></i>${e(info(k)[0])}</span><b>${num((100 * v) / total, 1)}%</b></div>`,
     )
     .join('')}</div>`,
   iconButton(
     'shares',
     'chart-no-axes-column',
     'Inspect mode share definitions',
   ),
 )}
 ${section(
   'Explore the network',
   `<div class="place-list">${[
     ['KL Sentral', 'Rail interchange', 'train-front', 'sentral'],
     ['Port Klang', 'Freight & coastal roads', 'ship', 'port'],
     ['Kajang', 'MRT & feeder services', 'bus-front', 'kajang'],
   ]
     .map(
       ([name, detail, ic, id]) =>
         `<button data-place="${id}"><i>${icon(ic, 18)}</i><span><b>${name}</b><small>${detail}</small></span>${icon('arrow-up-right', 16)}</button>`,
     )
     .join('')}</div>`,
 )}
 ${button('region-detail', 'chart-no-axes-combined', 'Regional results', 'class="outline full"')}`;
}
function prettyExample(j) {
  return (
    {
      car_passenger: 'Shared car passenger',
      pillion: 'Motorcycle passenger',
      wheelchair: 'Wheelchair or mobility aid',
      bike_transit: 'Cycle to transit',
      freight: 'Freight delivery',
    }[j.mode] || info(j.mode)[0]
  );
}
function journeys(s) {
  const j = s.journey,
    modes = [
      'transit',
      'walk',
      'wheelchair',
      'cycle',
      'bike_transit',
      'park_ride',
      'bus',
      'car',
      'car_passenger',
      'motorcycle',
      'pillion',
      'taxi',
      'freight',
      'micromobility',
    ];
  return `<div class="group"><div class="group-head"><h3>Trace a journey</h3>${icon('route')}</div><form id="journey-form">${label('From', select('origin', zopts(s), s.origin))}${label('To', select('dest', zopts(s), s.dest))}${label(
    'Travel mode',
    select(
      'trip-mode',
      modes.map((k) => [
        k,
        {
          wheelchair: 'Wheelchair / mobility aid',
          bike_transit: 'Bike to transit',
          park_ride: 'Park and ride',
          pillion: 'Motorcycle passenger',
          car_passenger: 'Car passenger',
        }[k] || info(k)[0],
      ]),
      s.tripMode,
    ),
  )}<label class="check"><input type="checkbox" id="step-free" ${s.stepFree ? 'checked' : ''}>Require step-free access</label><button class="primary full" type="submit">${icon('route')}Trace journey</button></form></div>
 ${j ? section(j.feasible === false ? 'Route unavailable' : 'Journey itinerary', j.feasible === false ? `<p>${e(j.reason || j.message || 'No feasible path under these constraints.')}</p>` : `<div class="journey-summary"><b>${num(j.minutes, 1)} min</b><span>RM ${num(j.costRM, 2)} · ${num(j.boardings)} boardings</span></div><ol class="legs">${(j.legs || []).map((l, i) => `<li style="--leg:${info(l.mode)[2]}"><button data-leg="${i}" title="Follow this leg"><b>${e(info(l.mode)[0])}</b><span>${time(l.startMinute)}–${time(l.endMinute)} · ${e(l.role)}</span></button><small>${e(l.from)} → ${e(l.to)} · ${num(l.distanceKm, 1)} km · RM ${num(l.costRM, 2)}</small>${l.waitMinutes > 0 ? `<button class="leg-depart" data-stage="depart-${i}">After ${num(l.waitMinutes, 1)} min wait ${icon('arrow-right', 12)}</button>` : ''}</li>`).join('')}</ol><p class="fine">${e(j.stepFree ? 'Step-free path requested · lift and crossing status unverified.' : j.uncertainty || 'Modelled itinerary.')}</p><p class="fine">Journey ${e(j.id)} · ${j.personJourneys} person journey${j.personJourneys === 1 ? '' : 's'}</p>${j.vehicles?.length ? `<details class="fleet-detail" ${['taxi', 'freight'].includes(j.mode) ? 'open' : ''}><summary>Vehicle movements</summary>${j.vehicles.map((v, i) => `<button data-movement="${i}">${icon(info(v.mode)[1], 14)}${e(v.role)} · ${num(v.occupancy)} aboard</button>`).join('')}${j.mode === 'freight' ? '<button data-stage="loading">Inspect loading stop</button>' : ''}</details>` : ''}${button('follow', 'navigation', 'Follow journey', 'class="outline full"')}${j.mode === 'car' ? button('junction', 'traffic-cone', 'Watch a Kajang junction', 'class="text-btn full"') : ''}`) : ''}
 ${section('Replay examples', `<div class="link-list">${(s.active?.examples || []).map((j, i) => `<button data-example="${i}">${icon(info(j.mode)[1], 16)}<span>${e(j.name || prettyExample(j))}</span>${icon('chevron-right', 14)}</button>`).join('')}</div>`)}`;
}
function scenario(s) {
  const opts = zopts(s);
  const [name, base, min, max, step, unit] = edits[s.editType];
  const saved = s.saved || [];
  const groups = [
    ['Stations & stops','train-front','new_station',['new_station','step_free']],
    ['Buses','bus','feeder_frequency',['feeder_frequency','feeder_route','bus_lane']],
    ['Trains','tram-front','rail_frequency',['rail_frequency','rail_extension']],
    ['Streets & active travel','bike','crossing',['crossing','cycle_route','close_road','parking','toll','taxi_pickup']],
  ];
  const help = {
    new_station: 'Place a station to model a connection from its nearest reporting zone. Without a pin, the model uses the selected authority centre.',
    feeder_route: 'Draw from a pickup point towards rail. The model links a feeder ending within 5 km of a matching boarding station and adjusts service in the affected zones.',
    rail_extension: 'Draw between different reporting zones to model a new rail connection. Within one zone the model adjusts local access only.',
    cycle_route: 'The alignment selects reporting zones where the model improves cycling speed.',
    step_free: 'Test a zone-wide access improvement using modelled journey times.',
  };
  return `${title(s, 'Build the network', 'Klang Valley transport sandbox')}<div class="content">${section(
    'Build tools',
    `<div class="build-tools">${groups.map(([name,ic,tool,types]) => `<button type="button" data-build-tool="${tool}" aria-pressed="${types.includes(s.editType)}">${icon(ic,18)}${name}</button>`).join('')}</div><form id="scenario-form">${label(
      'Change',
      select(
        'edit-type',
        Object.entries(edits).map(([k, v]) => [k, v[0]]),
        s.editType,
      ),
    )}${help[s.editType] ? '<p class="fine">'+help[s.editType]+'</p>' : ''}${label('Local authority', select('edit-zone', opts, s.editZone))}${
      s.editType === 'close_road'
        ? label(
            'Directed link',
            select(
              'edit-link',
              (s.baseline?.links || [])
                .filter(
                  (l) =>
                    l.origin === s.editZone || l.destination === s.editZone,
                )
                .map((l) => [l.id, l.name + ' · ' + l.id]),
            ),
          )
        : ''
    }${label(name, `<div class="number-field"><input id="edit-value" type="number" required min="${min}" max="${max}" step="${step}" value="${s.editValue ?? base}"><span>${unit}</span></div>`)}${['new_station','feeder_route', 'rail_extension', 'rezoning', 'cycle_route'].includes(s.editType) ? button('draw', 'pencil-ruler', s.geometry ? 'Edit placement on map' : s.editType === 'new_station' ? 'Place station on map' : 'Draw on map', 'class="outline full"') : ''}${label(
      'Evaluation year',
      select(
        'edit-year',
        [
          [2025, '2025 · baseline year'],
          [2030, '2030 · five years'],
          [2035, '2035 · ten years'],
        ],
        s.year,
      ),
    )}${label(
      'Behaviour and supply',
      select(
        'edit-assumption',
        [
          ['central', 'Central assumptions'],
          ['low', 'Low response'],
          ['high', 'High response'],
        ],
        s.assumption || 'central',
      ),
    )}<button type="submit" class="primary full" ${s.busy ? 'disabled' : ''}>${icon('play', 15)}${s.busy ? 'Running scenario…' : s.editingPlanIndex != null ? 'Run revised plan' : 'Run scenario'}</button></form>`,
  )}
 ${s.scenario ? section('Plan contents', '<ul>'+s.scenario.scenario.edits.map((edit,i) => '<li><button type="button" class="text-btn" data-edit-plan="'+i+'">Edit '+e(edits[edit.type]?.[0] || edit.type)+' · '+e(edit.zoneId || 'all')+' · '+num(edit.value,2)+'</button></li>').join('')+'</ul>') : ''}
 ${button('mission','flag','Try the Kajang access challenge','class="outline full"')}
 ${s.scenario ? section('Compared with baseline', deltaTable(s) + `${button('inspect-change', 'route', 'Inspect largest flow change', 'class="text-btn full"')}<div class="action-pair">${button('toggle-compare', 'columns-2', s.compare ? 'Single map' : 'Compare maps', 'class="outline"')}${button('save', 'save', 'Save', 'class="outline"')}</div><div class="action-pair">${button('growth', 'building-2', 'Growth', 'class="text-btn"')}${button('reset-scenario', 'rotate-ccw', 'Reset edits', 'class="text-btn"')}</div>`) : ''}
 ${section(
   'Detailed road assignment',
   pagesEdition ? '<p class="fine">Regional scenarios calculate on this device. Explore the prepared native road and transit studies.</p>' + button('native-studies','cpu','View MATSim studies','class="outline full"') :
   `<p class="fine">Run MATSim with the edited network, vehicle capacities and proxy transit timetable.</p>${label(
     'Population sample',
     select(
       'native-rate',
       [
         [0.0005, '1 in 2,000 · regional'],
         [0.002, '1 in 500 · higher resolution'],
       ],
       0.0005,
     ),
   )}${button('native', 'cpu', 'Run MATSim', 'class="outline full" ' + (s.busy ? 'disabled' : ''))}`,
 )}
 ${section('Saved scenarios', saved.length ? `<div class="link-list">${saved.map((v, i) => `<button data-saved="${i}">${icon('git-branch', 16)}<span>${e(v.id)}</span>${icon('chevron-right', 14)}</button>`).join('')}</div>` : '<p class="fine">Saved scenarios will appear here on this device.</p>')}
 ${button('cases','route','Explore trips and station evidence','class="outline full"')}${button('import', 'upload', 'Import scenario or evidence', 'class="outline full"')}</div>`;
}
export function deltaTable(s) {
  const a = (s.reference || s.baseline)?.summary,
    b = s.scenario?.summary;
  if (!a || !b) return '';
  return (
    '<div class="stat-list">' +
    [
      ['Mean journey time', 'meanMinutes', 'min'],
      ['Transit boardings', 'transitBoardings', ''],
      ['Road vehicle distance', 'vehicleKm', 'km'],
      ['Jobs within 45 min', 'jobs45', ''],
    ]
      .map(
        ([n, k, u]) =>
          `<div><span>${n}</span><b>${b[k] - a[k] > 0 ? '+' : ''}${num(b[k] - a[k], k === 'meanMinutes' ? 2 : 0)} ${u}</b></div>`,
      )
      .join('') +
    '</div>'
  );
}
function evidence(s) {
  return `${title(s, 'Evidence', 'Sources, assumptions and validation coverage.')}<div class="content">${section('Regional coverage', `<div class="stat-list"><div><span>Reporting zones</span><b>${num(s.active?.zones?.length)}</b></div><div><span>Directed model links</span><b>${num(s.active?.links?.length)}</b></div><div><span>Time zone</span><b>UTC+8</b></div></div>`)}<div class="link-list evidence-menu">${[
    ['sources', 'database', 'Source register'],
    ['audit', 'list-checks', 'Coverage & validation'],
    ['assumptions', 'sliders-horizontal', 'Model assumptions'],
    ['access', 'waypoints', 'Jobs and services within reach'],
    ['junction', 'traffic-cone', 'Kajang junction replay'],
    ['engines', 'workflow', 'Engine diagnostics'],
    ['observations', 'activity', 'Observed transport'],
    ['about', 'info', 'Upstream attribution'],
    ['import', 'upload', 'Import data'],
  ]
    .map(
      ([a, i, n]) =>
        `<button data-action="${a}">${icon(i)}<span>${n}</span>${icon('chevron-right', 16)}</button>`,
    )
    .join('')}</div></div>`;
}
function missionDebrief(s) {
  if (!s.scenario || s.missionRun !== s.scenario.runId) return '';
  const runs = [s.reference || s.baseline, s.scenario];
  const zones = runs.map(run => run.zones.find(zone => zone.id === 'kajang'));
  if (zones.some(zone => !zone?.periods?.am)) return '';
  const measures = [
    ['Jobs within 45 min by transit', zones.map(z => z.access?.am?.transit?.['45']), 0],
    ['Mean journey time (min)', zones.map(z => z.periods.am.meanMinutes), 2],
    ['Walking (person-min)', zones.map(z => z.periods.am.walkingMinutes), 0],
    ['Road vehicle distance (km)', zones.map(z => z.periods.am.vehicleKm), 0],
  ];
  const edit = s.scenario.scenario.edits[0];
  return `<section class="group" id="mission-debrief" tabindex="-1"><h3>Decision debrief</h3>
    <p>${e(edits[edit.type][0])} · ${num(edit.value, 2)} ${e(edits[edit.type][5])}</p>
    <table class="mission-table"><caption>Kajang origins · modelled morning peak</caption>
    <thead><tr><th scope="col">Measure</th><th scope="col">Baseline</th><th scope="col">Trial</th></tr></thead>
    <tbody>${measures.map(([label,values,digits]) => `<tr><th scope="row">${label}</th>${values.map(v => `<td>${num(v,digits)}</td>`).join('')}</tr>`).join('')}</tbody></table>
    <p class="fine">Job access is estimated from the reporting zone. Walking totals cover all modelled journeys starting in Kajang.</p>
    ${button('mission-replay','columns-2','Replay both maps at 08:00','class="primary full"')}
    <p class="fine">Scrub the timeline to inspect other periods. The debrief summarises the morning peak.</p></section>`;
}
function mission(s) {
  const feeder = s.missionTool === 'feeder_frequency';
  return `${title(s, 'Klang Valley policy lab', 'Kajang · 2025 baseline')}<div class="content">${section('Improve access from Kajang',
    `<p>Can more residents reach jobs within 45 minutes by transit? Test a change, then weigh access against walking time and road travel.</p>
    <form id="mission-form">${label('Policy lever', select('mission-tool', [['feeder_frequency','Feeder service frequency'],['parking','Parking charge']],s.missionTool))}
    ${label(feeder ? 'Service frequency' : 'Parking charge change',select('mission-value',
      (feeder ? [1.5,2,3] : [1,2,4]).map(v => [v,feeder ? v+'× baseline service' : '+RM '+v]),s.missionValue))}
    <button class="primary full" ${s.busy || !s.active ? 'disabled' : ''}>${icon('play',16)}${s.busy ? 'Running trial…' : 'Run Kajang trial'}</button></form>`)}
    ${missionDebrief(s)}
    <div class="link-list">${button('go-scenarios','sliders-horizontal','Open full scenario studio')}${button('cases','route','Explore trips and station evidence')}</div></div>`;
}
export function panel(s) {
  if (s.nav === 'mission') return mission(s);
  if (s.nav === 'scenarios') return scenario(s);
  if (s.nav === 'evidence') return evidence(s);
  return `${s.tab === 'people' ? title(s, 'People through the day', s.peopleMode === 'presence' && s.active?.scenario.year > 2025 ? s.active.scenario.year+' scenario · representative weekday' : 'Wednesday 15 October 2025') : title(s, 'Klang Valley', 'Multimodal transport simulation')}<div class="panel-tabs">${tab('people', 'People', s, 'users-round')}${tab('overview', 'Overview', s, 'chart-no-axes-column')}${tab('journeys', 'Journeys', s, 'route')}</div><div class="content">${s.tab === 'people' ? peopleInspector() : s.tab === 'journeys' ? journeys(s) : overview(s)}</div>`;
}
