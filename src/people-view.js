import { escape as e, icon, modal, num, short, time } from './ui.js';

export const peopleModes = [
  ['presence', 'People present'],
  ['komuter', 'KTM Komuter · hourly trips'],
  ['rapid', 'Rapid Rail · daily trips'],
  ['', 'Transport network'],
];

export function peopleSelector() {
  return '<label class="people-switch">' + icon('users-round', 16) +
    '<select id="people-mode" aria-label="Map view">' +
    peopleModes.map(([key, title]) => '<option value="' + key + '">' + title + '</option>').join('') +
    '</select>' + icon('chevron-down', 12) + '</label>';
}
const signed = n => (n < 0 ? '−' : n > 0 ? '+' : '') + short(Math.abs(n));
const hourLabel = hour => time(hour * 60) + '–' + time((hour + 1) * 60);
export function peakButtons() {
  return '<div class="people-peaks" role="group" aria-label="Choose a journey hour">' +
    [[8,'Morning','08:00'],[18,'Evening','18:00']].map(([h,label,t]) =>
      '<button type="button" data-people-hour="' + h + '" aria-pressed="false">' + label +
      ' <span>' + t + '</span></button>').join('') + '</div>';
}
function residentSummary(detail,hour) {
  if (!detail.residentFlows) return null;
  const returning = hour >= 12;
  const rows = detail.residentFlows[returning ? 'returning' : 'outbound'];
  const within = rows.find(r => r.id === detail.zoneId);
  return {
    rows: rows.filter(r => r.id !== detail.zoneId && r.count >= .5),
    within, heading: returning ? 'Returning home' : 'Leaving home',
    preposition: returning ? 'From' : 'To',
  };
}
function residentSection(flow,detail,hour) {
  const list = flow.rows.map(r => ({name:r.name,value:r.count}));
  const same = flow.within;
  return '<section class="people-section resident-section"><h3>' + e(detail.name) + ' residents</h3>' +
    peakButtons() + '<div class="people-od"><div><b>' + flow.heading + ' · ' + flow.preposition.toLowerCase() +
    ' other areas</b></div><small>Estimated trips · ' + hourLabel(hour) + ' MYT</small>' +
    (list.length ? counterpartRows(list,'resident') : '<p>No cross-area trips this hour.</p>') +
    (same ? '<p>Within ' + e(same.name) + ' <b>≈' + num(same.count) + '</b></p>' : '') + '</div></section>';
}
function counterpartRows(rows, direction) {
  const list = (rows || []).filter(row => row.value >= .5).sort((a,b) => b.value - a.value);
  if (!list.length) return '<p>No counterpart rows to display.</p>';
  const render = items => items.map(row => '<li><span>' + e(row.name) + '</span><b>' + num(row.value) + '</b></li>').join('');
  const rest = list.length > 5 ? '<details data-flow-list="' + direction + '"><summary>See all ' + list.length +
    '</summary><ol start="6">' + render(list.slice(5)) + '</ol></details>' : '';
  return '<ol>' + render(list.slice(0,5)) + '</ol>' + rest;
}

function chart(profile, home, minute, mode) {
  if (mode === 'rapid' || !profile?.length) return '';
  const stock = mode === 'presence', current = Math.floor(minute / 60) % 24;
  const series = profile.slice(0,24).map(y => Number.isFinite(y) ? (stock ? y - home : y) : null);
  const maximum = Math.max(1,...series.filter(Number.isFinite).map(Math.abs));
  return '<section class="people-section"><h3>' +
    (stock ? 'Change since midnight' : 'Trips by transaction hour') +
    '</h3><div class="people-chart ' + (stock ? 'signed-chart' : '') + '" role="group" aria-label="Jump to an hour">' +
    series.map((n,h) => {
      const label = time(h*60) + ' · ' + (n == null ? 'No matched station records' : stock ? signed(n) + ' people' : num(n) + ' trip ends');
      return '<button type="button" data-people-hour="' + h + '" aria-label="' + label + '" title="' + label +
        '" class="' + (h === current ? 'active-hour ' : '') + (n == null ? 'unreported' : n >= 0 ? 'gain' : 'loss') +
        '" style="--m:' + Math.max(1, Math.round(100 * Math.abs(n)/maximum)) + '%"><i></i></button>';
    }).join('') + '</div><div class="people-axis"><span>00</span><span>06</span><span>12</span><span>18</span><span>24h</span></div></section>';
}

export function peopleLegend(mode) {
  if (mode === 'presence') return '<span><i class="people-dot loss"></i>Fewer</span><span><i class="people-dot gain"></i>More than midnight</span>';
  return '<span><i class="people-dot station"></i>' + (mode === 'rapid' ? 'Rapid Rail · daily trips' : 'Komuter · hourly trips') + '</span>';
}

export function peopleInspector() {
  return '<div class="people-focus"><label for="people-focus">Inspect an area</label><div><select id="people-focus"></select>' +
    '<button type="button" data-action="people-locate" aria-label="Zoom to selected area" title="Zoom to selection">' +
    icon('locate-fixed',16) + '</button></div></div>' +
    '<div id="people-readout"><p>Loading movement data…</p></div>' +
    '<button data-action="people-sources" class="outline full">' + icon('database',16) + 'Data and method</button>';
}

function evidenceNote(mode,detail) {
  if (mode === 'rapid') return 'Recorded gate pairs for the full day. Trip counts stay fixed as the clock moves.';
  if (mode === 'komuter') return 'Recorded trips grouped by the ticket transaction hour. Arrival times are unavailable.';
  return detail.kind === 'authority' ? 'Estimated resident presence. Zoom in to explore where activity concentrates.' :
    'Modelled local allocation using residential population and mapped activity sites.';
}

export function updatePeopleInspector(city, state) {
  const mode = state.peopleMode, picker = document.querySelector('#people-focus');
  const output = document.querySelector('#people-readout');
  if (!mode || !output || !picker) return;
  const options = city?.peopleOptions?.() || [];
  const detail = city?.peopleDetail?.(state.peopleId || undefined) || city?.peopleDetail?.();
  const hour = Math.floor(state.minute / 60) % 24;
  const status = city?.peopleStatus?.() || {};
  if (!detail) {
    output.textContent = status.error || 'Loading movement data…';
    return;
  }
  const cell = detail.kind === 'cell' && !options.some(item => item.id === detail.id);
  const entries = cell ? [{id:detail.id,name:detail.name},...options] : options;
  const optionsKey = [mode,entries.length,cell ? detail.id : ''].join('|');
  if (picker.dataset.options !== optionsKey) {
    picker.replaceChildren(...entries.map(item => new Option(item.name,item.id)));
    picker.dataset.options = optionsKey;
  }
  picker.value = detail.id;
  picker.closest('.people-focus').querySelector('label').textContent = mode === 'presence' ? 'Inspect an area' : 'Inspect a station';
  const stock = mode === 'presence';
  const selected = state.peopleId === detail.id;
  const flow = stock && selected ? residentSummary(detail,hour) : null;
  const range = mode === 'rapid' ? '15 October · full day' : hourLabel(hour) + ' MYT';
  const label = stock ? 'Estimated people present' : 'Recorded station trip ends';
  const reported = [detail.arrivals,detail.departures].filter(Number.isFinite);
  const main = stock ? detail.present : reported.length ? reported.reduce((a,b)=>a+b,0) : null;
  const summary = '<div class="people-metric"><span>' + label + '</span><strong>' + (stock ? '≈' : '') + (stock ? short(main) : main == null ? 'No records' : num(main)) + '</strong>' +
    (stock ? '<b class="' + (detail.delta < 0 ? 'loss' : 'gain') + '">' + signed(detail.delta) + ' since midnight</b>' :
      '<b>' + e(range) + '</b>') + '</div>';
  const presenceMix = stock && [detail.atHome,detail.atActivity,detail.enRoute].every(Number.isFinite) ?
    '<div class="people-mix">' + [['At home',detail.atHome],['At activities',detail.atActivity],['In transit',detail.enRoute]].map(([label,value]) =>
      '<span><small>'+label+'</small><b>'+short(value)+'</b></span>').join('') + '</div>' : '';
  const names = stock ? ['Arrivals from', 'Departures to'] : ['Trips from', 'Trips to'];
  const sides = [[names[0],detail.arrivals,detail.inbound],[names[1],detail.departures,detail.outbound]];
  const scope = stock && state.compare ? (state.peopleSide === 'other' ? 'Scenario · ' : 'Baseline · ') : '';
  const flows = '<section class="people-section"><div class="people-section-head"><h3>Origins and destinations</h3><small>' + e(range) + '</small></div>' +
    (detail.flowScope && detail.kind === 'cell' ? '<p class="people-note">' + e(detail.flowScope) + '</p>' : '') +
    sides.map(([title,total,rows],index) => '<div class="people-od"><div><b>' + title + '</b><span>' + (Number.isFinite(total) ? num(total) : 'Unreported') + '</span></div>' +
      counterpartRows(rows,index ? 'out' : 'in') + '</div>').join('') + '</section>';
  const changed = [detail.id, selected, mode, state.compare && state.peopleSide, Math.floor(state.minute/5), state.active?.runId].join('|');
  if (output.dataset.key !== changed) {
    const focusedHour = output.contains(document.activeElement) && document.activeElement.dataset.peopleHour;
    const focusInPeakButtons = !!document.activeElement?.closest('.people-peaks');
    const expanded = [...output.querySelectorAll('details[open]')].map(el=>el.dataset.flowList);
    output.innerHTML = (flow ? residentSection(flow,detail,hour) : '') + summary + presenceMix + '<p class="people-note">' + e(scope + evidenceNote(mode,detail)) + '</p>' +
      chart(detail.profile,detail.home,state.minute,mode) + flows;
    for (const section of output.querySelectorAll('details')) section.open = expanded.includes(section.dataset.flowList);
    output.dataset.key = changed;
    if (typeof focusedHour === 'string') output.querySelector((focusInPeakButtons ? '.people-peaks ' : '.people-chart ') + '[data-people-hour="' + focusedHour + '"]')?.focus({preventScroll:true});
  }
  const quick = document.querySelector('#people-quick');
  quick.hidden = !state.peoplePicked || !selected;
  if (!quick.hidden) {
    quick.querySelector('.quick-name').textContent = detail.name + (flow ? ' residents' : '');
    quick.querySelector('.quick-period').textContent = flow ? flow.heading + ' · ' + hourLabel(hour) + ' MYT' :
      stock ? short(detail.present)+' present · '+signed(detail.delta)+' since midnight' : num(detail.departures)+' starting · '+num(detail.arrivals)+' ending';
    quick.querySelector('.people-peaks').hidden = !flow;
    const example = quick.querySelector('.quick-route');
    example.hidden = !flow;
    if (flow) {
      const top = flow.rows[0];
      example.querySelector('span').textContent = top ? (hour < 12 ? 'Top destination' : 'Top origin') + ' · ' + top.name : 'No cross-area trips';
      example.querySelector('b').textContent = top ? '≈' + num(top.count) + ' trips' : '';
    }
  }
  for (const button of document.querySelectorAll('.people-peaks button')) {
    button.setAttribute('aria-pressed',String(Number(button.dataset.peopleHour) === hour));
  }
}

export function explainPeople() {
  modal('Where the movement data comes from','<div class="dialog-body"><h3>People present</h3><p>The model starts residents at home. They travel to activities and return during the day. Circle area tracks the estimated number of people present. The outline marks midnight. Teal means a gain and rust means a loss. Travellers are shared between home and activity areas during their journey.</p>' +
    '<p>Tap an area to follow its residents. Before noon, the arrows show departures from home in the selected hour. From noon, they show arrivals back home from each activity area. Wider lines carry more estimated trips. The moving dots show direction at an illustrative speed. With reduced motion enabled, arrowheads show direction. The inspector also counts trips within the home authority.</p>' +
    '<p>Home locations use WorldPop’s 2025 population grid reconciled to DOSM totals. Regional origin–destination demand, modelled travel times and activity schedules determine when people leave and return. Komuter transactions help shape rail timing. Mapped workplaces, schools and other activity sites distribute visits within each authority. Zoom through 4 km, 2 km and 1 km grids. Individual trips and building occupancy are unknown.</p>' +
    '<h3>Recorded rail journeys</h3><p>KTMB publishes station pairs by ticket transaction hour. Prasarana publishes daily Rapid Rail gate pairs. The rail views show trips with both ends matched to stations inside the study area. The replay covers 19,036 Komuter trips between 43 mapped regional stations and 681,999 Rapid Rail trips across 146 station identifiers on 15 October. One person can make several trips.</p>' +
    '<p><a href="https://data.gov.my/data-catalogue/ridership_od_komuter" target="_blank" rel="noreferrer">KTMB hourly trips</a> · <a href="https://data.gov.my/data-catalogue/ridership_od_rapidrail_daily" target="_blank" rel="noreferrer">Rapid Rail daily trips</a> · <a href="https://github.com/5hadowblaze/lintas-klang-valley/blob/main/model/PEOPLE.md" target="_blank" rel="noreferrer">Model equations, assumptions and coverage</a></p></div>');
}
