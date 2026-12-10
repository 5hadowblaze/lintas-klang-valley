import {sitePath} from './paths.js';
import {pagesEdition} from './ui.js';
import booleanValid from '@turf/boolean-valid';
import lengthKm from '@turf/length';
import areaM2 from '@turf/area';
import './style.css';
import './people.css';
import { explainPeople, updatePeopleInspector, peopleLegend } from './people-view.js';
import 'maplibre-gl/dist/maplibre-gl.css';
import { createCity } from './map/city.js';
import { shell } from './shell.js';
import { panel, layerRows, edits } from './panels.js';
import {
  icon,
  escape as e,
  num,
  short,
  time,
  periodOf,
  periods,
  info,
  button,
  iconButton,
  modal,
  notify,
  fetchJSON,
  postJSON,
  download,
} from './ui.js';
import { observationPlayback } from './observed.js';
import { showDialog } from './reports.js';
const $ = (q) => document.querySelector(q);
$('#app').innerHTML = shell;
const saved = () => {
  try {
    return JSON.parse(localStorage.getItem('lintas-scenarios') || '[]');
  } catch {
    return [];
  }
};
const query = new URLSearchParams(location.search);
const requestedView = query.get('view');
const initialHour = query.has('hour') ? Number(query.get('hour')) : 8;
const initialMinute = Number.isInteger(initialHour) && initialHour >= 0 && initialHour < 24 ? 60*initialHour : 480;
const missionLanding = !requestedView && !query.has('place') && !query.has('hour');
const initialPeopleMode = missionLanding || requestedView === 'transport' ? null :
  ['komuter','rapid'].includes(requestedView) ? requestedView : 'presence';
const s = {
  nav: missionLanding ? 'scenarios' : 'explore',
  missionTool: 'feeder_frequency',
  missionValue: 2,
  missionRun: null,
  tab: initialPeopleMode ? 'people' : 'overview',
  peopleMode: initialPeopleMode,
  lastPeopleMode: initialPeopleMode || 'presence',
  peopleId: initialPeopleMode ? query.get('place') || null : null,
  peoplePicked: !!(initialPeopleMode && query.get('place')),
  peopleSide: 'main',
  minute: initialMinute,
  period: periodOf(initialMinute),
  reportPeriod: 'daily',
  playing: !query.has('hour') && initialPeopleMode !== 'rapid' && !matchMedia('(prefers-reduced-motion: reduce)').matches,
  speed: initialPeopleMode ? 900 : 10,
  roadChoice: 'matsim',
  compare: false,
  observed: false,
  view3d: true,
  baseline: null,
  active: null,
  scenario: null,
  sourceList: [],
  city: null,
  other: null,
  searchIndex: [],
  journey: null,
  selected: null,
  busy: false,
  origin: 'petaling-jaya',
  dest: 'kuala-lumpur',
  tripMode: 'transit',
  stepFree: false,
  editType: 'feeder_frequency',
  editZone: 'kajang',
  editValue: 2,
  editingPlanIndex: null,
  geometry: null,
  year: 2025,
  saved: saved(),
  layers: {
    underground: false,
    rail: true,
    bus: false,
    road: true,
    stations: true,
    vehicles: true,
    walking: false,
    cycling: false,
    buildings: true,
    density: false,
    flows: false,
  },
};
const reference = () => s.reference || s.baseline;
const observations = observationPlayback(() => s.city);
const historyMode = () => s.observed === 'history';
const places = [
  {
    id: 'sentral',
    name: 'KL Sentral',
    detail: 'Rail interchange',
    coordinates: [101.6866, 3.1346],
    zoom: 16,
    kind: 'place',
  },
  {
    id: 'klcc',
    name: 'KLCC / Petronas Twin Towers',
    detail: 'Kuala Lumpur',
    coordinates: [101.7117, 3.1579],
    zoom: 15.2,
    kind: 'place',
  },
  {
    id: 'port',
    name: 'Port Klang',
    detail: 'Klang',
    coordinates: [101.395, 3.002],
    zoom: 13.5,
    kind: 'place',
  },
  {
    id: 'kajang',
    name: 'Kajang',
    detail: 'MRT & feeder services',
    coordinates: [101.7902, 2.9828],
    zoom: 14.5,
    kind: 'place',
  },
];
let syncing = false,
  bootError = '',
  lastSecond = -1,
  selectedVersion = 0,
  lastFollow = null;
function render() {
  $('#panel-body').innerHTML =
    '<button data-action="panel" class="panel-close" aria-label="Close inspector">' +
    icon('x') +
    '</button>' +
    panel(s);
  document.body.dataset.workspace = s.nav;
  document
    .querySelectorAll('button[data-nav]')
    .forEach((n) => n.classList.toggle('active', n.dataset.nav === (s.nav === 'mission' ? 'scenarios' : s.nav)));
  $('[data-action="toggle-compare"]').classList.toggle('on', s.compare);
  $('#run-status').textContent = s.observed
    ? historyMode()
      ? 'Archive · 15 Oct 2025'
      : 'Observed bus positions'
    : s.active
      ? (s.active === s.baseline ? 'Baseline' : 'Scenario') +
        ' · 15 Oct 2025 · Modelled' +
        (s.active.scenario.year > 2025
          ? ' · ' + s.active.scenario.year + ' horizon'
          : '')
      : bootError || 'Preparing regional replay';
  $('#map-legend').innerHTML =
    '<span><i class="line rail"></i>Rail</span>' +
    (s.layers.bus ? '<span><i class="line bus"></i>Bus</span>' : '') +
    (s.layers.road ? '<span><i class="line road"></i>Road</span>' : '') +
    (s.layers.density ? '<span>Density · persons/km²</span>' : '') +
    (s.layers.flows ? '<span>OD · person journeys</span>' : '');
  if (!s.layers.rail) $('#map-legend').firstElementChild?.remove();
  if (s.compare)
    $('#map-legend').insertAdjacentHTML(
      'beforeend',
      '<span class="diff-key"><i></i>Fewer · unchanged · more veh/h</span>',
    );
  if (s.layers.vehicles)
    $('#map-legend').insertAdjacentHTML(
      'beforeend',
      '<button data-action="sampling" class="legend-notes">Sampled movements ' +
        icon('info', 10) +
        '</button>',
    );
  if (!$('#layer-pop').hidden)
    $('#layer-pop').innerHTML =
      '<h3>Map layers</h3>' +
      layerRows(s) +
      '<label class="field"><span>Road volumes</span><select id="road-engine"><option value="assignment">Regional assignment</option>' +
      (s.active?.nativeRoadMetrics
        ? '<option value="matsim">MATSim QSim events</option>'
        : '') +
      '</select></label>';
  if ($('#road-engine')) $('#road-engine').value = roadEngine();
  $('#people-mode').value = s.peopleMode || '';
  if (s.peopleMode) {
    $('#map-legend').innerHTML = peopleLegend(s.peopleMode);
    document.body.dataset.people = s.peopleMode;
  } else delete document.body.dataset.people;
  updateClock(true);
}
function peoplePanel() {
  const city = s.compare && s.peopleSide === 'other' ? s.other : s.city;
  updatePeopleInspector(city, s);
}
function updateClock(force = false) {
  const m = Math.floor(s.minute);
  const clockUnit = historyMode() ? Math.floor(s.minute * 60) : m;
  if (!force && lastSecond === clockUnit) return;
  lastSecond = clockUnit;
  $('#clock').textContent = time(m);
  const historic = historyMode(),
    slider = $('#scrub');
  slider.min = historic ? 480 : 0;
  const limit = s.peopleMode ? 1439 : 1799;
  slider.max = historic ? 484.9833 : limit;
  slider.disabled = s.peopleMode === 'rapid';
  $('#speed').disabled = s.peopleMode === 'rapid';
  $('#play').disabled = s.peopleMode === 'rapid';
  slider.step = historic ? 1 / 60 : 1;
  slider.value = s.minute;
  slider.style.setProperty(
    '--fill',
    (historic ? (100 * (s.minute - 480)) / 5 : (100 * m) / limit) + '%',
  );
  $('.ticks').innerHTML = (
    historic
      ? ['08:00', '08:01', '08:02', '08:03', '08:05']
      : s.peopleMode ? ['00:00', '06:00', '12:00', '18:00', '24:00'] : ['00:00', '06:00', '12:00', '18:00', '24:00', '30:00']
  )
    .map((t) => '<span>' + t + '</span>')
    .join('');
  $('#period-label').textContent = s.peopleMode === 'rapid' ? 'Full-day station totals' : periods[periodOf(m)];
  if (s.peopleMode && (force || s.peopleMinute !== Math.floor(m/5))) {
    s.peopleMinute = Math.floor(m/5);
    peoplePanel();
  }
  $('#play').innerHTML = icon(s.playing ? 'pause' : 'play', 20);
  $('#play').setAttribute(
    'aria-label',
    s.playing ? 'Pause replay' : 'Play replay',
  );
  $('#speed').textContent = s.speed + '×';
  $('#clock-mode').innerHTML =
    (s.observed
      ? historyMode()
        ? 'Historical GPS'
        : 'Observed feed'
      : s.active && s.active !== s.baseline
        ? 'Scenario replay'
        : 'Baseline replay') +
    ' ' +
    icon('chevron-down', 13);
}
function roadEngine() {
  return s.roadChoice === 'matsim' &&
    s.active?.nativeRoadMetrics &&
    reference()?.nativeRoadMetrics
    ? 'matsim'
    : 'assignment';
}
const nativeViews = new WeakMap();
function roadView(r) {
  if (!r || roadEngine() !== 'matsim' || !r.nativeRoadMetrics) return r;
  if (!nativeViews.has(r))
    nativeViews.set(r, {
      ...r,
      links: r.links.map((l) => ({ ...l, periods: r.nativeRoadMetrics[l.id] })),
    });
  return nativeViews.get(r);
}
function bindRun(city, r) {
  if (city && r) city.setRun(roadView(r), s.period);
}
function setTime(value) {
  s.minute = historyMode()
    ? Math.max(480, Math.min(484 + 59 / 60, Number(value)))
    : s.peopleMode ? (Number(value) + 1440) % 1440 : (Number(value) + 1800) % 1800;
  if (historyMode()) observations.historical(s.minute);
  const p = periodOf(s.minute);
  if (s.period !== p) {
    s.period = p;
    bindRun(s.city, s.compare ? reference() : s.active);
    bindRun(s.other, s.active);
    if (s.selected) selection(s.selected);
  }
  s.city?.setTime(s.minute);
  s.other?.setTime(s.minute);
  updateClock();
}
let lastTick;
function tick(t) {
  if (lastTick && s.playing && (!s.peopleMode || s.city?.peopleStatus?.().ready) && (!s.observed || historyMode()))
    setTime(s.minute + (Math.min(t - lastTick, 250) * s.speed) / 60000);
  if (historyMode() && s.minute >= 484 + 59 / 60 && s.playing) {
    s.playing = false;
    updateClock(true);
  }
  lastTick = t;
  requestAnimationFrame(tick);
}
function setPeopleMode(mode) {
  if (s.peopleMode === mode) return;
  const previous = s.peopleMode;
  s.peopleMode = mode;
  s.peopleId = null;
  s.peoplePicked = false;
  s.peopleSide = 'main';
  $('#people-quick').hidden = true;
  if (previous === 'rapid') s.playing = s.resumePeoplePlayback ?? !matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (mode === 'rapid') { s.resumePeoplePlayback = s.playing; s.playing = false; }
  if (mode) {
    s.lastPeopleMode = mode;
    if (!previous) { s.networkSpeed = s.speed; s.speed = s.peopleSpeed || 900; }
    if (s.observed) { s.observed = false; s.city?.setObserved(false); }
    s.city?.follow(null);
    selectedVersion++;
    s.selected = null;
    $('#selection').hidden = true;
  } else if (previous) { s.peopleSpeed = s.speed; s.speed = s.networkSpeed || 10; }
  s.city?.setPeopleMode(mode);
  s.other?.setPeopleMode(mode);
  if (mode && s.minute >= 1440) setTime(s.minute % 1440);
}
function selectPeople(id, side = 'main', picked = true) {
  s.peopleSide = side;
  s.peopleId = id;
  s.peoplePicked = picked;
  s.city?.setPeopleSelection(id);
  s.other?.setPeopleSelection(id);
  selectedVersion++;
  s.selected = null;
  $('#selection').hidden = true;
  $('#people-quick').hidden = !picked;
  peoplePanel();
}
function nav(n, tab) {
  s.nav = n;
  if (tab) s.tab = tab;
  setPeopleMode(n === 'explore' && s.tab === 'people' ? s.lastPeopleMode : null);
  document.body.classList.add('panel-open');
  render();
  $('#panel-body').scrollTop = 0;
}
function camera(source, c) {
  if (!s.compare || syncing || !c) return;
  const target = source === 'main' ? s.other : s.city;
  if (!target) return;
  const other = target.getCamera();
  if (
    other &&
    Math.abs(c.zoom - other.zoom) < 1e-5 &&
    Math.abs(c.bearing - other.bearing) < 1e-4 &&
    Math.abs(c.pitch - other.pitch) < 1e-4 &&
    Math.abs(c.elevation - other.elevation) < 0.02 &&
    JSON.stringify(c.center) === JSON.stringify(other.center)
  )
    return;
  syncing = true;
  try {
    target.setCamera(c, { peer: true });
  } finally {
    syncing = false;
  }
}
async function initCity(target, which) {
  const city = await createCity(target, {
    onPick: (p) => {
      if (s.peopleMode) selectPeople(null,which,false);
      selection({ ...p, mapSide: which });
    },
    onPeoplePick: (p) => selectPeople(p.id, which),
    onPeopleUpdate: () => { if (s.peopleMode) peoplePanel(); },
    onCamera: (c) => camera(which, c),
    onDrawError: (msg) => notify(msg),
    onDraw: (g) => {
      const feature = { type: 'Feature', properties: {}, geometry: g };
      if (
        !booleanValid(feature) ||
        (g.type === 'LineString'
          ? lengthKm(feature) < 0.01
          : g.type === 'Polygon' && areaM2(feature) < 10)
      ) {
        notify(
          'Draw a valid route longer than 10 m or an area larger than 10 m²',
        );
        s.geometry = null;
        return;
      }
      s.geometry = g;
      document.body.classList.add('panel-open');
      s.city?.setDrawing(null);
      $('#drawing-bar').hidden = true;
      render();
      notify('Geometry attached to this intervention');
    },
  });
  Object.entries(s.layers).forEach(([k, v]) => city.setLayer(k, v));
  city.setPeopleMode(s.peopleMode);
  if (s.peopleId) city.setPeopleSelection(s.peopleId);
  city.setTime(s.minute);
  return city;
}
function navigatePlace(p) {
  $('#people-quick').hidden = true;
  $('#matches').hidden = true;
  $('#place-search').value = '';
  document.body.classList.remove('panel-open');
  s.city?.follow(null);
  if (s.peopleMode === 'presence' && p.kind === 'zone') {
    const zoom = s.city?.getCamera().zoom;
    const reframe = matchMedia('(max-width: 760px)').matches && zoom < 9.5 && s.peopleId !== p.id;
    selectPeople(p.id);
    if (!reframe && Number.isFinite(zoom)) s.city.flyTo(p.coordinates, Math.min(9.4, zoom));
    return;
  }
  if (s.peopleMode) selectPeople(null,'main',false);
  s.city?.flyTo(p.coordinates, p.zoom || 14.5);
  if (p.kind === 'place' && p.id === 'sentral') {
    const station = s.searchIndex.find(
      (x) => x.kind === 'station' && /^kl sentral$/i.test(x.name),
    );
    if (station) p = { ...station, coordinates: p.coordinates };
  }
  selection(p);
}
function search() {
  const val = $('#place-search').value.toLowerCase().trim();
  let rows = val
    ? s.searchIndex
        .filter((p) => p.name?.toLowerCase().includes(val))
        .sort(
          (a, b) =>
            (s.peopleMode === 'presence' ? Number(b.kind === 'zone' && b.name.toLowerCase() === val) -
              Number(a.kind === 'zone' && a.name.toLowerCase() === val) : 0) ||
            Number(b.name.toLowerCase().startsWith(val)) -
            Number(a.name.toLowerCase().startsWith(val)),
        )
        .slice(0, 9)
    : places;
  $('#matches').innerHTML = rows.length
    ? rows
        .map(
          (p) =>
            `<button data-search-id="${s.searchIndex.indexOf(p)}">${icon(p.kind === 'station' ? 'train-front' : p.kind === 'road' ? 'route' : 'map-pin', 16)}<span>${e(p.name)}<small>${e(s.peopleMode === 'presence' && p.kind === 'zone' ? 'Resident journeys by area' : p.detail || p.kind)}</small></span></button>`,
        )
        .join('')
    : '<p>No matching place in this inventory.</p>';
  $('#matches').hidden = false;
}
const services = (patterns) =>
  [...new Set((patterns || []).map((id) => id.split(':')[1] || id))].join(', ');
const row = (name, value) =>
  `<div><span>${e(name)}</span><b>${e(value)}</b></div>`;
const roadClassLabels = {
  taxi: 'Occupied taxi / e-hailing',
  emptyTaxi: 'Empty taxi / e-hailing',
  van: 'Delivery van',
  lorry: 'Lorry',
};
async function selection(p) {
  if (!p) return;
  const ticket = ++selectedVersion;
  s.selected = p;
  const c = p.properties || {},
    r = roadView(p.mapSide === 'main' && s.compare ? reference() : s.active);
  let body = '',
    head = p.name || c.name || p.id,
    type = p.kind || 'place';
  if (type === 'building') {
    body =
      row('Height', c.height ? num(c.height, 1) + ' m' : 'Unavailable') +
      row('Height source', c.heightSource || c.height_source || 'Unverified') +
      row('Footprint', 'Overture Maps');
  } else if (type === 'road' || type === 'link') {
    const l = r?.links?.find((l) => l.id === p.id || l.id === c.modelLinkId);
    const d = l?.periods[s.period];
    if (l) head = l.name;
    body = d
      ? '<p>Regional demand assigned to a representative corridor. Street-level traffic counts are unavailable.</p>' +
        row('Direction', l.origin + ' → ' + l.destination) +
        row('Corridor flow', num(d.vehiclesPerHour, 1) + ' veh/h') +
        (Number.isFinite(d.sampleCount)
          ? row('Native sample', num(d.sampleCount) + ' entries × ' + num(r.engineProducts.matsim.weight) + ' vehicles')
          : '') +
        row('Speed', num(d.speedKph, 1) + ' km/h') +
        Object.entries(d.byClass || {})
          .map(([k, v]) => row(roadClassLabels[k] || info(k)[0], num(v, 1) + ' veh/h'))
          .join('')
      : '<p>Mapped road. A directional model flow is unavailable for this street.</p>';
    if (l && s.scenario) {
      const b = roadView(reference()).links.find((x) => x.id === l.id)?.periods[
          s.period
        ],
        a = roadView(s.scenario).links.find((x) => x.id === l.id)?.periods[
          s.period
        ];
      if (a && b)
        body +=
          row('Baseline', num(b.vehiclesPerHour, 1) + ' veh/h') +
          row('Scenario', num(a.vehiclesPerHour, 1) + ' veh/h') +
          row(
            'Scenario − baseline',
            num(a.vehiclesPerHour - b.vehiclesPerHour, 1) + ' veh/h',
          );
    }
    if (l)
      body +=
        row(
          'Flow engine',
          roadEngine() === 'matsim' ? 'MATSim QSim' : 'Regional assignment',
        ) +
        row('Reporting period', periods[s.period]) +
        row('Link', l.id);
  } else if (type === 'zone') {
    const z = r?.zones.find((z) => z.id === p.id);
    if (z)
      body =
        row('Residents', num(z.population)) +
        row('Jobs · estimate', num(z.jobs)) +
        row(
          'Origin journeys',
          short(
            r.od
              .filter((x) => x.origin === p.id && x.period === s.period)
              .reduce((a, b) => a + b.journeys, 0),
          ),
        ) +
        button(
          'zone-report',
          'chart-no-axes-column',
          'Zone results',
          'class="text-btn"',
        ) +
        button('trace-from', 'route', 'Trace from here', 'class="text-btn"');
  } else if (type === 'station') {
    body =
      row('Routes', services(c.routes) || c.route || 'See schedule') +
      '<p>Loading departure inventory…</p>';
  } else if (type === 'vehicle' || type === 'traveller') {
    body =
      row('Evidence', c.sourceType || c.source || 'Modelled') +
      Object.entries(c)
        .filter(
          ([k, v]) =>
            [
              'origin',
              'destination',
              'mode',
              'role',
              'vehicleId',
              'serviceId',
              'state',
              'journeyId',
              'status',
              'serviceDate',
              'geometrySource',
              'timestamp',
              'occupancy',
              'waiting',
            ].includes(k) && typeof v !== 'object',
        )
        .map(([k, v]) =>
          row(
            k,
            k === 'timestamp' && Number.isFinite(v)
              ? new Date(v * 1000).toLocaleString('en-GB', {
                  timeZone: 'Asia/Kuala_Lumpur',
                }) + ' MYT'
              : v,
          ),
        )
        .join('') +
      button(
        'follow-picked',
        'navigation',
        'Follow movement',
        'class="text-btn"',
      );
  } else
    body =
      row('Location', p.detail || c.description || 'Klang Valley') +
      (p.coordinates
        ? row(
            'Coordinates',
            p.coordinates
              .slice(0, 2)
              .map((x) => Number(x).toFixed(4))
              .join(', '),
          )
        : '');
  const draw = (content) => {
    if (ticket !== selectedVersion) return;
    $('#selection').hidden = false;
    $('#selection').innerHTML =
      `<div class="selection-title"><div><small>${e(type)} · ${type === 'station' ? 'Schedule inventory' : 'Regional replay'}</small><h3>${e(head)}</h3></div>${iconButton('close-selection', 'x', 'Close selection')}</div><div class="stat-list">${content}</div>`;
  };
  draw(body);
  if (type === 'station') {
    try {
      const result = await fetchJSON(
        '/api/v1/stations/' +
          encodeURIComponent(p.id) +
          '/departures?minute=' +
          Math.floor(s.minute),
      );
      draw(
        row(
          'Services',
          services(c.routes || result.station?.routes) || 'Unspecified',
        ) +
          (result.observedUsage
            ? row(
                'Gate entries · 15 Oct 2025',
                num(result.observedUsage.entries),
              )
            : '') +
          row('Schedule date', result.serviceDate || 'Unknown') +
          (result.rows?.length
            ? result.rows
                .slice(0, 4)
                .map((d) =>
                  row(
                    d.route || d.service || 'Scheduled',
                    d.label || time(d.minute),
                  ),
                )
                .join('')
            : '<p>No matched departure in the prepared schedule.</p>') +
          (s.city?.stopReplay?.(p.id, s.minute)
            ? button(
                'replay-stop',
                'navigation',
                'Watch a scheduled stop',
                'class="text-btn"',
              )
            : ''),
      );
    } catch {
      draw('<p>No matching prepared timetable at this point.</p>');
    }
  }
}
async function compare(force) {
  if (force === false || s.compare) {
    s.compare = false;
    s.peopleSide = 'main';
    $('#map-other').hidden = true;
    $('#compare-labels').hidden = true;
    s.other?.destroy();
    s.other = null;
    s.city?.setElevationLock(false);
    bindRun(s.city, s.active);
    s.city?.resize();
    render();
    return;
  }
  if (!s.baseline || !s.city) {
    notify('The regional replay is loading');
    return;
  }
  if (!s.scenario) {
    await runScenario(
      {
        ...s.baseline.scenario,
        id: 'Kajang · double feeder frequency',
        edits: [{ type: 'feeder_frequency', zoneId: 'kajang', value: 2 }],
      },
      false,
    );
  }
  if (!s.scenario) return;
  s.observed = false;
  s.city.setObserved(false);
  $('#map-message').textContent = '';
  const cam = s.city.getCamera();
  $('#map-other').hidden = false;
  $('#compare-labels').hidden = false;
  s.city.resize();
  try {
    s.other = await initCity($('#map-other'), 'other');
    cam.elevation = s.city.groundElevation(cam.center) ?? cam.elevation;
    s.city.setElevationLock(true, cam.elevation, true);
    s.other.setElevationLock(true, cam.elevation, false);
    s.city.setCamera(cam);
    s.other.setCamera(cam, { peer: true });
    bindRun(s.city, reference());
    bindRun(s.other, s.scenario);
    s.other.setReference?.(roadView(reference()));
    s.other.setTime(s.minute);
    s.compare = true;
    render();
  } catch (err) {
    s.city.setElevationLock(false);
    s.other?.destroy();
    s.other = null;
    $('#map-other').hidden = true;
    $('#compare-labels').hidden = true;
    s.city.resize();
    throw err;
  }
}
async function runScenario(spec, refresh = true) {
  if (s.busy) return;
  s.busy = true;
  render();
  $('#map-message').textContent = 'Computing regional scenario…';
  try {
    let job = await postJSON('/api/v1/runs', spec);
    while (job.status === 'queued' || job.status === 'running') {
      await new Promise((r) => setTimeout(r, 350));
      job = await fetchJSON('/api/v1/jobs/' + job.jobId);
    }
    if (job.status !== 'complete') throw Error(job.error || 'Scenario failed');
    const result = await fetchJSON('/api/v1/runs/' + job.runId);
    s.reference = result.comparisonRunId
      ? await fetchJSON('/api/v1/runs/' + result.comparisonRunId)
      : s.baseline;
    s.editingPlanIndex = null;
    s.scenario = result;
    s.active = result;
    s.observed = false;
    s.city?.setObserved?.(false);
    s.journey = null;
    bindRun(s.city, s.compare ? reference() : s.active);
    bindRun(s.other, s.active);
    if (refresh) notify('Scenario ready · ' + result.runId);
    return result;
  } finally {
    s.busy = false;
    $('#map-message').textContent = '';
    render();
  }
}
function scenarioSpec() {
  const edit = {
    type: s.editType,
    zoneId: s.editZone,
    value: Number($('#edit-value')?.value ?? s.editValue),
  };
  if (s.geometry) edit.geometry = s.geometry;
  if (s.editType === 'close_road') edit.linkId = $('#edit-link')?.value;
  const year = Number($('#edit-year')?.value || s.year);
  const previous = (s.scenario?.scenario?.edits || []).filter(
    (x, index) => index !== s.editingPlanIndex &&
      !(
        x.type === edit.type &&
        x.zoneId === edit.zoneId &&
        x.linkId === edit.linkId &&
        ((!x.geometry && !edit.geometry) || JSON.stringify(x.geometry) === JSON.stringify(edit.geometry))
      ),
  );
  return {
    ...(s.scenario?.scenario || s.baseline.scenario),
    id:
      edits[s.editType][0] +
      ' · ' +
      (s.baseline.zones.find((z) => z.id === s.editZone)?.name || s.editZone),
    year,
    ...(s.assumption ? { assumption: s.assumption } : {}),
    edits: [...previous, edit],
  };
}
async function trace() {
  s.origin = $('#origin').value;
  s.dest = $('#dest').value;
  s.tripMode = $('#trip-mode').value;
  s.stepFree = $('#step-free').checked;
  s.journey = await fetchJSON(
    '/api/v1/runs/' +
      s.active.runId +
      '/journey?' +
      new URLSearchParams({
        origin: s.origin,
        destination: s.dest,
        mode: s.tripMode,
        period: s.period,
        step_free: s.stepFree,
      }),
  );
  render();
  if (s.journey.feasible !== false) follow(s.journey);
}
function follow(j) {
  s.journey = j;
  s.origin = j.origin;
  s.dest = j.destination;
  s.tripMode = j.mode;
  s.stepFree = !!j.stepFree;
  s.playing = true;
  const first = j.legs?.[0];
  const start =
    first?.startMinute ?? first?.startMin ?? j.startMinute ?? j.departMinute;
  if (Number.isFinite(start)) setTime(start);
  s.city?.follow(j);
  lastFollow = j;
  render();
}
function changeView() {
  s.view3d = !s.view3d;
  if (s.view3d) s.city?.setCamera({ ...s.city.getCamera(), pitch: 50 });
  else s.city?.topDown();
  $('.camera-view').textContent = s.view3d ? '3D' : '2D';
}
function commuteExamples() {
  return (s.active?.examples || []).filter(j =>
    j.origin === 'petaling-jaya' && j.destination === 'kuala-lumpur' &&
    j.period === 'am' && ['transit', 'bike_transit'].includes(j.mode));
}
function tripStudies() {
  const trips = commuteExamples();
  modal('Trip studies', `<div class="dialog-body case-list">
    <section><h3>Petaling Jaya to Kuala Lumpur</h3><p>Compare morning commutes in the active model. Select an itinerary to follow its legs on the map.</p>
    ${trips.map(j => `<button data-action="case-${e(j.mode)}"><span><strong>${j.mode === 'transit' ? 'Walk to transit' : 'Cycle to transit'}</strong><small>${j.legs.map(l => e(info(l.mode)[0])).join(' → ')}</small></span><b>${num(j.minutes, 1)} min</b></button>`).join('') || '<p>No matching examples are available for this run.</p>'}</section>
    <section><h3>What if Kajang feeders ran twice as often?</h3><p>Compare estimated travel times and the jobs or services within reach under two schedules.</p>${button('kajang-access', 'git-compare-arrows', 'Compare feeder schedules')}</section>
    <section><h3>Where did Rawang riders travel?</h3><p>Explore KTM ticket transactions for 08:00 MYT on 15 October 2025.</p><a href="${sitePath('/')}?view=komuter&amp;place=ktmb%3A17800&amp;hour=8">View Rawang station evidence →</a></section></div>`);
}
function openCommute(mode) {
  const trip = commuteExamples().find(j => j.mode === mode);
  if (!trip) return;
  $('#dialog').close();
  nav('explore', 'journeys');
  follow(trip);
  $('.journey-summary')?.scrollIntoView({block: 'nearest'});
}
const actions = {
  mission: () => nav('mission'),
  'mission-replay': async () => {
    if (!s.compare) await compare();
    if (s.compare) {
      document.body.classList.remove('panel-open');
      setTime(480);
      s.playing = !matchMedia('(prefers-reduced-motion: reduce)').matches;
      updateClock(true);
    }
  },
  cases: tripStudies,
  'case-transit': () => openCommute('transit'),
  'case-bike_transit': () => openCommute('bike_transit'),
  'people-details': () => nav('explore', 'people'),
  'people-locate': () => {
    const city = s.compare && s.peopleSide === 'other' ? s.other : s.city;
    const detail = city?.peopleDetail?.(s.peopleId || undefined) || city?.peopleDetail?.();
    if (!detail || !Number.isFinite(detail.lon) || !Number.isFinite(detail.lat)) return;
    selectPeople(detail.id,s.peopleSide);
    document.body.classList.remove('panel-open');
    city.flyTo([detail.lon,detail.lat],detail.kind === 'authority' ? 11.4 : 14.1);
  },
  'people-sources': explainPeople,
  'go-scenarios': () => nav('scenarios'),
  'toggle-compare': () => compare(),
  'close-dialog': () => $('#dialog').close(),
  panel: () => document.body.classList.toggle('panel-open'),
  'close-selection': () => {
    selectedVersion++;
    s.selected = null;
    $('#selection').hidden = true;
    s.city?.follow(null);
  },
  'toggle-layers': () => {
    $('#layer-pop').hidden = !$('#layer-pop').hidden;
    render();
  },
  'zoom-in': () => s.city?.zoomBy(1),
  'zoom-out': () => s.city?.zoomBy(-1),
  orbit: () => s.city?.orbit(),
  reset: () => {
    if (s.peopleMode) selectPeople(null,'main',false);
    s.city?.follow(null);
    s.city?.reset();
    $('#selection').hidden = true;
    s.selected = null;
  },
  view: changeView,
  play: () => {
    if (s.observed && !historyMode()) {
      notify('Refresh bus GPS from the clock menu');
      return;
    }
    if (historyMode() && s.minute >= 484 + 59 / 60) setTime(480);
    s.playing = !s.playing;
    updateClock(true);
  },
  speed: () => {
    const speeds = s.peopleMode ? [60, 240, 900, 1800] : [1, 10, 60, 240];
    s.speed = speeds[(speeds.indexOf(s.speed) + 1) % speeds.length];
    updateClock(true);
  },
  'clock-mode': () =>
    modal(
      'Replay source',
      `<div class="dialog-body link-list">${[['baseline', 'history', 'Baseline day replay'], ...(s.scenario ? [['scenario', 'git-branch', 'Scenario day replay']] : []), ...(pagesEdition ? [] : [['history', 'history', 'Archived bus replay · 15 Oct 2025']]), ['observed', 'radio', 'Latest saved bus positions'], ...(s.observed === 'current' && !pagesEdition ? [['refresh', 'refresh-cw', 'Refresh bus GPS']] : [])].map(([k, i, n]) => `<button data-clock="${k}">${icon(i)}${n}</button>`).join('')}</div>`,
    ),
  draw: () => {
    document.body.classList.remove('panel-open');
    $('#drawing-bar').firstChild.textContent = s.editType === 'new_station'
      ? 'Tap the map to place a station. ' : 'Tap vertices on the map, then finish. ';
    $('[data-action="finish-draw"]').hidden = s.editType === 'new_station';
    $('#drawing-bar').hidden = false;
    s.city?.setDrawing(
      s.editType === 'new_station' ? 'point' : s.editType === 'rezoning'
        ? 'polygon'
        : s.editType === 'feeder_route'
          ? 'street'
          : 'route',
    );
  },
  'finish-draw': async () => {
    const geom = await s.city?.finishDrawing();
    if (!geom) notify('Add more vertices before finishing the geometry');
  },
  'cancel-draw': () => {
    s.city?.setDrawing(null);
    $('#drawing-bar').hidden = true;
  },
  follow: () => s.journey && follow(s.journey),
  'follow-picked': () => s.city?.follow(s.selected),
  'trace-from': () => {
    s.origin = s.selected.id;
    nav('explore', 'journeys');
  },
  save: () => {
    const spec = s.scenario.scenario;
    s.saved = [spec, ...s.saved.filter((x) => x.id !== spec.id)];
    localStorage.setItem('lintas-scenarios', JSON.stringify(s.saved));
    render();
    notify('Scenario saved on this device');
  },
  'reset-scenario': async () => {
    if (s.compare) await compare(false);
    s.scenario = null;
    s.editingPlanIndex = null;
    s.reference = null;
    s.active = s.baseline;
    s.geometry = null;
    s.journey = null;
    bindRun(s.city, s.active);
    render();
  },
  'export-links': async () => {
    if (pagesEdition) {
      const {pagesExport} = await import('./pages-api.js');
      download(s.active.runId+'-link-flows.csv', await pagesExport(s.active,'links',roadEngine()));
      return;
    }
    const a = document.createElement('a');
    a.href =
      '/api/v1/runs/' + s.active.runId + '/links.csv?engine=' + roadEngine();
    a.download = '';
    a.click();
  },
  'export-people': async () => {
    if (pagesEdition) {
      notify('Preparing resident-tour sample on this device');
      const {pagesExport} = await import('./pages-api.js');
      download(s.active.runId+'-population.zip', await pagesExport(s.active,'population'));
      return;
    }
    const a = document.createElement('a');
    a.href = '/api/v1/runs/' + s.active.runId + '/population.zip';
    a.download = '';
    a.click();
    notify('Preparing resident-tour sample');
  },
  'export-run': () => download(s.active.runId + '.json', s.active),
  'export-spec': () => download('scenario.json', s.active.scenario),
  'import-choose': () => $('#import-file').click(),
  'evidence-template': () => {
    const a = document.createElement('a');
    a.href = pagesEdition ? sitePath('/pages-data/templates/' + $('#import-kind').value + '.csv') : '/api/v1/import/' + $('#import-kind').value + '/template';
    a.download = '';
    a.click();
  },
  'od-template': () =>
    download(
      'person-od.csv',
      'origin,destination,period,mode,purpose,trips,units,date,source\nkajang,kuala-lumpur,am,car,work,100,person_journeys,2025-10-15,example-scenario\n',
      'text/csv',
    ),
  'inspect-change': () => {
    const current = roadView(s.scenario),
      period = s.period;
    if (!current) return;
    const by = new Map(roadView(reference()).links.map((l) => [l.id, l]));
    const sorted = current.links
      .map((l) => ({
        l,
        delta:
          l.periods[period].vehiclesPerHour -
          (by.get(l.id)?.periods[period].vehiclesPerHour || 0),
      }))
      .sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
    const l = sorted[0].l;
    const xy = l.coordinates[Math.floor(l.coordinates.length / 2)];
    s.city?.flyTo(xy, 12.5);
    selection({
      kind: 'road',
      id: l.id,
      name: l.name,
      coordinates: xy,
      mapSide: 'other',
    });
  },
  'native-studies': () => showDialog('native-studies', s),
  native: async () => {
    const r = s.active;
    if (!r || s.busy) return;
    const rate = Number($('#native-rate')?.value || 0.0005);
    s.busy = true;
    render();
    const msg = $('#map-message');
    try {
      let job = await fetchJSON(
        '/api/v1/runs/' + r.runId + '/native?rate=' + rate,
        { method: 'POST' },
      );
      while (['queued', 'running'].includes(job.status)) {
        msg.textContent =
          'MATSim · ' +
          job.status +
          ' · ' +
          (rate * 100).toFixed(2) +
          '% sample';
        await new Promise((ok) => setTimeout(ok, 700));
        job = await fetchJSON('/api/v1/jobs/' + job.jobId);
      }
      if (job.status !== 'complete')
        throw Error(job.error || 'Native run failed');
      const native = await fetchJSON('/api/v1/runs/' + job.runId);
      s.scenario = s.active = native;
      bindRun(s.city, s.compare ? reference() : native);
      bindRun(s.other, native);
      s.other?.setReference?.(roadView(reference()));
      notify('MATSim run ready · ' + job.runId);
    } finally {
      s.busy = false;
      msg.textContent = '';
      render();
    }
  },
  'replay-stop': () => {
    const replay = s.city?.stopReplay?.(s.selected?.id, s.minute);
    if (!replay) {
      notify('No matched scheduled path at this stop');
      return;
    }
    s.observed = false;
    s.city.setObserved(false);
    s.layers[replay.mode] = true;
    s.city.setLayer(replay.mode, true);
    s.speed = 10;
    setTime(replay.approachMinute);
    s.city.followStopReplay(replay);
    s.playing = true;
    $('#selection').hidden = true;
    $('#map-message').textContent = '';
    render();
  },
  'stop-follow': () => {
    s.city?.follow(null);
    lastFollow = null;
    notify('Free camera');
  },
};
async function handleAction(a) {
  if (a === 'sampling') {
    const legend = s.city?.legend?.() || {};
    modal(
      'Reading the map',
      '<div class="dialog-body">' +
        Object.entries(legend)
          .map(([k, v]) => '<p><b>' + e(k) + '</b> · ' + e(v) + '</p>')
          .join('') +
        '</div>',
    );
    return;
  }
  if (actions[a]) return actions[a]();
  await showDialog(a, s);
}
function guard(fn) {
  return (...args) =>
    Promise.resolve()
      .then(() => fn(...args))
      .catch((err) => {
        console.error(err);
        notify(err.message || String(err));
      });
}
document.addEventListener(
  'click',
  guard(async (ev) => {
    const b = ev.target.closest('button,[data-action]');
    if (!ev.target.closest('.search-wrap')) $('#matches').hidden = true;
    if (!ev.target.closest('#layer-pop,[data-action="toggle-layers"]'))
      $('#layer-pop').hidden = true;
    if (!b) return;
    if (b.dataset.peopleHour != null) {
      s.playing = false;
      setTime(Number(b.dataset.peopleHour) * 60);
      updateClock(true);
      return;
    }
    if (b.dataset.leg != null) {
      const leg = s.journey.legs[Number(b.dataset.leg)];
      setTime(leg.startMinute + 0.001);
      s.city?.follow(s.journey);
      s.playing = true;
      updateClock(true);
      return;
    }
    if (b.dataset.movement != null) {
      const v = s.journey.vehicles[Number(b.dataset.movement)];
      setTime(v.startMinute + 0.001);
      s.city?.follow({ ...s.journey, id: v.id, legs: [v] });
      s.playing = true;
      updateClock(true);
      return;
    }
    if (b.dataset.stage) {
      const j = s.journey;
      const l =
        b.dataset.stage === 'loading'
          ? j.legs.at(-1)
          : j.legs[Number(b.dataset.stage.split('-')[1])];
      setTime(
        b.dataset.stage === 'loading'
          ? l.endMinute - (l.loadingMinutes || 1) / 2
          : l.startMinute + (l.waitMinutes || 0) + 0.02,
      );
      s.city?.follow(j);
      updateClock(true);
      return;
    }
    if (b.dataset.editPlan != null) {
      const index = Number(b.dataset.editPlan);
      const edit = s.scenario.scenario.edits[index];
      s.editingPlanIndex = index;
      s.editType = edit.type;
      s.editZone = edit.zoneId;
      s.editValue = edit.value;
      s.geometry = edit.geometry || null;
      s.year = s.scenario.scenario.year;
      s.assumption = s.scenario.scenario.assumption;
      render();
      if (edit.linkId) $('#edit-link').value = edit.linkId;
      $('#edit-type').focus();
    } else if (b.dataset.buildTool) {
      s.editingPlanIndex = null;
      s.editType = b.dataset.buildTool;
      s.editValue = edits[s.editType][1];
      s.geometry = null;
      render();
    } else if (b.dataset.action) await handleAction(b.dataset.action);
    else if (b.dataset.nav) nav(b.dataset.nav);
    else if (b.dataset.tab) nav('explore', b.dataset.tab);
    else if (b.dataset.place)
      navigatePlace(places.find((x) => x.id === b.dataset.place));
    else if (b.dataset.searchId != null)
      navigatePlace(s.searchIndex[Number(b.dataset.searchId)]);
    else if (b.dataset.example != null)
      follow(s.active.examples[Number(b.dataset.example)]);
    else if (b.dataset.saved != null)
      await runScenario(s.saved[Number(b.dataset.saved)]);
    else if (b.dataset.clock) {
      const which = b.dataset.clock;
      if (which === 'history') await observations.openArchive();
      if (['observed','history','refresh'].includes(which) && s.peopleMode) {
        setPeopleMode(null);
        s.tab = 'overview';
      }
      const refreshing = which === 'refresh' && s.observed === 'current';
      $('#dialog').close();
      if (s.compare) await compare(false);
      s.observed =
        which === 'history'
          ? 'history'
          : ['observed', 'refresh'].includes(which)
            ? 'current'
            : false;
      s.active = which === 'scenario' ? s.scenario : s.baseline;
      if (!refreshing) {
        s.city?.setObserved?.(!!s.observed);
        s.city?.follow(null);
      }
      let message = '';
      if (s.observed) {
        s.layers.bus = true;
        s.city?.setLayer('bus', true);
        s.playing = false;
        if (historyMode()) {
          setTime(480);
          s.playing = true;
          message = 'Archived bus GPS · 15 Oct 2025 · 08:00–08:05 MYT';
        } else {
          $('#map-message').textContent = 'Reading bus feed…';
          const snapshot = await observations.current(which === 'refresh');
          setTime(snapshot.minute);
          message = snapshot.message;
        }
      }
      bindRun(s.city, s.active);
      $('#map-message').textContent = message;
      render();
    }
  }),
);
document.addEventListener(
  'change',
  guard(async (ev) => {
    const t = ev.target;
    if (t.id === 'people-mode') {
      const mode = t.value || null;
      s.nav = 'explore';
      s.tab = mode ? 'people' : 'overview';
      setPeopleMode(mode);
      render();
      return;
    }
    if (t.id === 'people-focus') {
      selectPeople(t.value, s.compare ? s.peopleSide : 'main');
      return;
    }
    if (t.id === 'road-engine') {
      s.roadChoice = t.value;
      bindRun(s.city, s.compare ? reference() : s.active);
      bindRun(s.other, s.active);
      s.other?.setReference?.(roadView(reference()));
      render();
      return;
    }
    if (t.dataset.layer) {
      s.layers[t.dataset.layer] = t.checked;
      s.city?.setLayer(t.dataset.layer, t.checked);
      s.other?.setLayer(t.dataset.layer, t.checked);
      render();
    }
    if (t.id === 'report-period') {
      s.reportPeriod = t.value;
      render();
    }
    if (t.id === 'edit-type') {
      s.editingPlanIndex = null;
      s.editType = t.value;
      s.editValue = edits[t.value][1];
      s.geometry = null;
      render();
    }
    if (t.id === 'mission-tool') {
      s.missionTool = t.value;
      s.missionValue = 2;
      render();
    }
    if (t.id === 'mission-value') s.missionValue = Number(t.value);
    if (t.id === 'edit-value') s.editValue = Number(t.value);
    if (t.id === 'edit-zone') {
      s.editZone = t.value;
      s.geometry = null;
      render();
    }
    if (t.id === 'edit-year') s.year = Number(t.value);
    if (t.id === 'edit-assumption') s.assumption = t.value;
    if (t.id === 'import-file' && t.files[0]) {
      const f = t.files[0];
      let spec;
      if (f.name.toLowerCase().endsWith('.json'))
        spec = JSON.parse(await f.text());
      else {
        const kind = $('#import-kind').value;
        const res = await fetchJSON(
          '/api/v1/import/' + kind + '?filename=' + encodeURIComponent(f.name),
          { method: 'POST', body: f },
        );
        const current = s.scenario?.scenario || s.baseline.scenario;
        spec = {
          ...current,
          id: f.name,
          evidenceIds: [...new Set([...(current.evidenceIds || []), res.id])],
        };
      }
      await runScenario(spec);
      $('#dialog').close();
      nav('scenarios');
    }
  }),
);
document.addEventListener('submit', (ev) => {
  ev.preventDefault();
  guard(async () => {
    if (ev.target.id === 'journey-form') await trace();
    if (ev.target.id === 'mission-form' && s.baseline && !s.busy) {
      const type = s.missionTool;
      const value = Number($('#mission-value').value);
      s.missionValue = value;
      const result = await runScenario({...s.baseline.scenario,
        id: edits[type][0] + ' · Kajang', edits: [{type, zoneId: 'kajang', value}]});
      if (result) {
        s.missionRun = result.runId;
        setTime(480);
        const zone = result.zones.find(z => z.id === 'kajang');
        if (zone) s.city?.flyTo([zone.lon, zone.lat], 10.5);
        render();
        document.querySelector('#mission-debrief')?.focus();
      }
    }
    if (ev.target.id === 'scenario-form') await runScenario(scenarioSpec());
  })();
});
$('#scrub').addEventListener('change', () => {
  if (s.selected) selection(s.selected);
});
$('#scrub').addEventListener('input', (ev) => setTime(ev.target.value));
$('#place-search').addEventListener('input', search);
$('#place-search').addEventListener('focus', search);
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') {
    $('#layer-pop').hidden = true;
    $('#matches').hidden = true;
    s.city?.follow(null);
    document.body.classList.remove('panel-open');
    return;
  }
  if (ev.target.matches('input,select,textarea') || $('#dialog').open) {
    if (ev.target.id === 'place-search' && ev.key === 'Enter')
      $('#matches button')?.click();
    return;
  }
  if (ev.key === '/') {
    ev.preventDefault();
    $('#place-search').focus();
  }
  if (ev.code === 'Space' && ev.target === document.body) {
    ev.preventDefault();
    actions.play();
  }
});
$('#dialog').addEventListener('click', (ev) => {
  if (ev.target === $('#dialog')) $('#dialog').close();
});
async function boot() {
  render();
  s.searchIndex = [...places];
  requestAnimationFrame(tick);
  const out = await Promise.allSettled([
    initCity($('#map-main'), 'main').then((city) => {
      s.city = city;
      bindRun(city, s.active);
    }),
    fetchJSON('/api/v1/baseline').then((r) => {
      s.active = s.baseline = r;
      bindRun(s.city, r);
      render();
      s.searchIndex.push(
        ...r.zones
          .filter((z) => Number.isFinite(z.lon))
          .map((z) => ({
            ...z,
            kind: 'zone',
            coordinates: [z.lon, z.lat],
            detail: 'Reporting zone',
            zoom: 12,
          })),
        ...r.links.map((l) => ({
          kind: 'road',
          id: l.id,
          name: l.name,
          coordinates: l.coordinates[Math.floor(l.coordinates.length / 2)],
          detail: 'Directed model link',
          zoom: 13,
        })),
      );
    }),
  ]);
  for (const [i, v] of out.entries())
    if (v.status === 'rejected') {
      console.error(v.reason);
      bootError = i === 0 ? 'Map unavailable' : 'Regional replay unavailable';
      $('#map-message').textContent = bootError + ' · ' + v.reason.message;
      render();
    }
  try {
    const f = await fetchJSON('/data/stations.geojson');
    s.searchIndex.push(
      ...f.features
        .map((f) => ({
          kind: 'station',
          ...f.properties,
          coordinates: f.geometry.coordinates,
          properties: f.properties,
          detail: (f.properties.feed || '') + ' station',
          zoom: 16,
        }))
        .filter((x) => x.name),
    );
  } catch {}
  document.body.dataset.ready = String(!!s.baseline && !!s.city);
}
Object.defineProperty(window, 'lintasDiagnostics', {
  value: (options = {}) => ({
    runId: s.active?.runId,
    scenarioId: s.scenario?.runId,
    people: s.city?.peopleStatus?.({rendered:!!options.rendered}),
    ...(options.people ? (() => {
      const requestedId = typeof options.people === 'string' ? options.people : s.peopleId;
      const detail = s.city?.peopleDetail?.(requestedId || undefined) || s.city?.peopleDetail?.();
      return {peopleDetail:detail,peopleScreen:detail && s.city.project([detail.lon,detail.lat])};
    })() : {}),
    camera: s.city?.getCamera(),
    otherCamera: s.other?.getCamera(),
    minute: s.minute,
    period: s.period,
    roadEngine: roadEngine(),
    drawing: s.geometry
      ? { type: s.geometry.type, coordinates: s.geometry.coordinates.length }
      : null,
    playing: s.playing,
    journeyId: s.journey?.id,
    selection: s.selected?.id,
    compare: s.compare,
    map: s.city?.stats?.(),
    ...(options.observedPositions && s.observed ? {
      observedPositions: s.city.movements().map(({id, coordinates}) => ({
        id, coordinates, screen: s.city.project(coordinates)
      }))
    } : {}),
  }),
});
boot();
