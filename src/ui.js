import { sitePath } from './paths.js';
export const pagesEdition = import.meta.env.VITE_PAGES === 'true';
import sprite from 'lucide-static/sprite.svg?url';
export const icon = (name, size = 17) =>
  `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><use href="${sprite}#${name}"></use></svg>`;
export const escape = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[
        c
      ],
  );
export const num = (value, digits = 0) =>
  Number.isFinite(Number(value)) && value != null
    ? Number(value).toLocaleString('en-GB', { maximumFractionDigits: digits })
    : '—';
export const short = (value) =>
  value == null || !Number.isFinite(Number(value))
    ? '—'
    : new Intl.NumberFormat('en-GB', {
        notation: 'compact',
        maximumFractionDigits: 2,
      }).format(value);
export const time = (value) =>
  `${String(Math.floor(value / 60)).padStart(2, '0')}:${String(Math.floor(value) % 60).padStart(2, '0')}`;
export const periodOf = (m) =>
  m >= 420 && m < 600 ? 'am' : m >= 960 && m < 1140 ? 'pm' : 'offpeak';
export const periods = {
  am: 'Morning peak',
  pm: 'Evening peak',
  offpeak: 'Off-peak',
  daily: 'All day',
};
export const modeInfo = {
  car: ['Private car', 'car-front', '#ce7845'],
  motorcycle: ['Motorcycle', 'bike', '#c2a24e'],
  transit: ['Public transport', 'train-front', '#526eaa'],
  bus: ['Bus', 'bus-front', '#238476'],
  rail: ['Rail', 'train-front', '#526eaa'],
  taxi: ['Taxi & e-hailing', 'car-taxi-front', '#967093'],
  walk: ['Walking', 'footprints', '#55876c'],
  cycle: ['Cycling', 'bike', '#61a5a0'],
  micromobility: ['Micromobility', 'bike', '#9b9974'],
  freight: ['Freight', 'truck', '#887c74'],
};
export function modeGroup(id) {
  const s = String(id).toLowerCase();
  if (/taxi|hail/.test(s)) return 'taxi';
  if (/motorcycle|pillion|motorbike/.test(s)) return 'motorcycle';
  if (/carpool|car_|car$|driver|passenger|private/.test(s)) return 'car';
  if (/walk|wheelchair|step.free/.test(s)) return 'walk';
  if (/micro/.test(s)) return 'micromobility';
  if (/cycle|bike/.test(s) && !/rail|bus|transit/.test(s)) return 'cycle';
  if (/rail|mrt|lrt|train/.test(s)) return 'rail';
  if (/bus|brt|shuttle/.test(s)) return 'bus';
  if (/transit|metro/.test(s)) return 'transit';
  return s;
}
export const info = (m) =>
  modeInfo[modeGroup(m)] || [
    String(m).replaceAll('_', ' '),
    'route',
    '#838c88',
  ];
export const layerInfo = {
  underground: ['Underground cutaway', 'layers', '#91978b'],
  rail: ['Rail lines', 'train-front', '#526eaa'],
  bus: ['Bus & feeder routes', 'bus-front', '#e1834e'],
  road: ['Road network', 'route', '#927c63'],
  stations: ['Stations', 'map-pin', '#566eab'],
  vehicles: ['Moving travellers', 'navigation', '#287e75'],
  walking: ['Walking', 'footprints', '#638967'],
  cycling: ['Cycling', 'bike', '#53a5a0'],
  buildings: ['Buildings', 'building-2', '#858a85'],
  density: ['Population density', 'chart-no-axes-column', '#a57a55'],
  flows: ['Origin–destination flows', 'waypoints', '#92739b'],
};
export const button = (action, iconName, text, other = '') =>
  `<button type="button" data-action="${action}" ${other}>${icon(iconName)}${text ? `<span>${text}</span>` : ''}</button>`;
export const iconButton = (action, iconName, label, extra = '') =>
  button(
    action,
    iconName,
    '',
    `class="icon-btn" title="${escape(label)}" aria-label="${escape(label)}" ${extra}`,
  );
export const label = (txt, control) =>
  `<label class="field"><span>${txt}</span>${control}</label>`;
export const select = (id, options, selected = '') =>
  `<select id="${id}">${options.map(([v, n]) => `<option value="${escape(v)}" ${String(v) === String(selected) ? 'selected' : ''}>${escape(n)}</option>`).join('')}</select>`;
export const modal = (title, body) => {
  document.querySelector('#dialog-inner').innerHTML =
    `<header class="dialog-head"><h2>${escape(title)}</h2>${iconButton('close-dialog', 'x', 'Close dialog')}</header>${body}`;
  const el = document.querySelector('#dialog');
  if (!el.open) el.showModal();
};
export const notify = (txt) => {
  const el = document.querySelector('#toast');
  el.textContent = txt;
  el.classList.add('show');
  clearTimeout(notify.timer);
  notify.timer = setTimeout(() => el.classList.remove('show'), 3800);
};
export const fetchJSON = async (url, options) => {
  if (pagesEdition && url.startsWith('/api/v1/')) {
    const {pagesRequest} = await import('./pages-api.js');
    return pagesRequest(url, options);
  }
  const res = await fetch(sitePath(url), options);
  if (!res.ok) {
    let err;
    try {
      err = (await res.json()).detail;
    } catch {}
    throw Error(
      typeof err === 'string' ? err : `Request failed (${res.status})`,
    );
  }
  return res.json();
};
export const postJSON = (url, data) =>
  fetchJSON(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
export function download(name, data, type = 'application/json') {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(
    data instanceof Blob ? data : new Blob(
      [typeof data === 'string' ? data : JSON.stringify(data, null, 2)],
      { type },
    ),
  );
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
