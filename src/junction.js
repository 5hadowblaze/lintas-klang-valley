import { escape as esc, fetchJSON, icon, modal, num } from './ui.js';
import './junction.css';

const lamps = { G: ['Protected green','#79db9c'], g: ['Yield on green','#b6d881'], y: ['Amber','#ffc55f'], r: ['Red','#f57866'] };
const direction = { l: 'Left turn', r: 'Right turn' };
const time = seconds => new Date((8 * 3600 + Math.floor(seconds)) * 1000).toISOString().slice(11, 19);
const $ = query => document.querySelector(query);
let dataPromise;

function at(samples, t) {
  if (!samples?.length || t < samples[0][0] || t > samples.at(-1)[0]) return null;
  let lo = 0, hi = samples.length - 1;
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2);
    if (samples[mid][0] <= t) lo = mid; else hi = mid - 1;
  }
  const a = samples[lo], b = samples[lo+1];
  if (!b || b[0] - a[0] > .51) return t - a[0] < .51 ? a : null;
  const k = (t - a[0]) / (b[0] - a[0]);
  const delta = (b[3] - a[3] + 540) % 360 - 180;
  return [t, a[1] + k*(b[1]-a[1]), a[2] + k*(b[2]-a[2]), a[3] + k*delta, a[4] + k*(b[4]-a[4])];
}

function paint(canvas, data, run, t) {
  const ctx = canvas.getContext('2d');
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  if (canvas.width !== Math.round(w*ratio) || canvas.height !== Math.round(h*ratio)) {
    canvas.width = Math.round(w*ratio); canvas.height = Math.round(h*ratio);
  }
  ctx.setTransform(ratio,0,0,ratio,0,0);
  const scale = Math.min(w/162, h/110);
  const sx = x => w/2 + x*scale, sy = y => h/2 - y*scale;
  function path(points, closed = false) {
    ctx.beginPath();
    points.forEach(([x,y],i) => i ? ctx.lineTo(sx(x),sy(y)) : ctx.moveTo(sx(x),sy(y)));
    if (closed) ctx.closePath();
  }
  const focus = run.focus, samples = run.tracks[focus.id];
  if(canvas._sceneKey!==run.focus.id+':'+canvas.width+':'+canvas.height) {
    ctx.fillStyle='#dfe4d9';ctx.fillRect(0,0,w,h);
    const axisStep = scale*25;
    ctx.lineWidth=.6; ctx.strokeStyle='#ced7c9';ctx.beginPath();
    for(let x=w/2%axisStep;x<w;x+=axisStep){ctx.moveTo(x,0);ctx.lineTo(x,h)}
    for(let y=h/2%axisStep;y<h;y+=axisStep){ctx.moveTo(0,y);ctx.lineTo(w,y)}
    ctx.stroke();
    ctx.lineCap = 'round';ctx.lineJoin = 'round';
    const surface = data.geometry.filter(lane => !lane.internal);
    for(const [border,color] of [[.7,'#9fa99f'],[0,'#505e5a']]) {
      for (const lane of surface) {
        path(lane.points);ctx.lineWidth=(lane.width+border)*scale;
        ctx.strokeStyle=color;ctx.stroke();
      }
    }
    ctx.fillStyle='#505e5a';
    for(const polygon of data.junctions){path(polygon,true);ctx.fill()}
    for(const lane of data.geometry.filter(l=>l.internal)){path(lane.points);ctx.lineWidth=lane.width*scale;ctx.strokeStyle='#505e5a';ctx.stroke()}
    const byLane = new Map(surface.map(lane=>[lane.id,lane]));
    for(const lane of surface) {
      const split=lane.id.lastIndexOf('_'), index=Number(lane.id.slice(split+1));
      if(!index)continue;
      const adjacent=byLane.get(lane.id.slice(0,split+1)+(index-1));
      if(!adjacent || adjacent.points.length!==lane.points.length)continue;
      const median=lane.points.map(([x,y],i)=>[(x+adjacent.points[i][0])/2,(y+adjacent.points[i][1])/2]);
      path(median);ctx.lineWidth=.85;ctx.strokeStyle='#d8dfd4a8';
      ctx.setLineDash([2.3*scale,2.7*scale]);ctx.stroke();
    }
    ctx.setLineDash([]);
    path(samples.map(p => [p[1],p[2]]));
    ctx.lineWidth=1.4;ctx.strokeStyle='#ffbd85aa';ctx.setLineDash([4,5]);ctx.stroke();ctx.setLineDash([]);
    const buffer=document.createElement('canvas');
    buffer.width=canvas.width;buffer.height=canvas.height;
    buffer.getContext('2d').drawImage(canvas,0,0);
    canvas._junctionScene=buffer;
    canvas._sceneKey=run.focus.id+':'+canvas.width+':'+canvas.height;
  } else {
    ctx.drawImage(canvas._junctionScene,0,0,w,h);
  }
  const signals = run.signals.findLast(row => row[0] <= t)?.[1] || '';
  // A lane can serve several movements with different aspects. Display the
  // selected car's movement on its own stop line; adjacent heads stay independent.
  const laneHeads = new Map();
  for (const light of data.lamps) {
    if (!laneHeads.has(light.lane)) laneHeads.set(light.lane, []);
    laneHeads.get(light.lane).push(light);
  }
  for (const heads of laneHeads.values()) {
    heads.forEach((head,i) => {
      const [a,b]=head.shape, dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy)||1;
      const offset=(i-(heads.length-1)/2)*1.05;
      const x=sx(b[0]-dy*offset/len), y=sy(b[1]+dx*offset/len);
      ctx.beginPath();ctx.arc(x,y,Math.max(1.9,scale*.53),0,Math.PI*2);
      ctx.fillStyle=lamps[signals[head.index]]?.[1] || '#8a9690';ctx.fill();
      ctx.lineWidth=1;ctx.strokeStyle='#293531';ctx.stroke();
    });
  }
  let stopped=0, moving=0;
  for(const [id,points] of Object.entries(run.tracks)) {
    const pos=at(points,t);
    if(!pos)continue;
    const x=sx(pos[1]), y=sy(pos[2]);
    if(x<0||x>w||y<0||y>h)continue;
    if(pos[4]<.1)stopped++;else moving++;
    ctx.save();ctx.translate(x,y);ctx.rotate(pos[3]*Math.PI/180);
    const selected=id===focus.id, carWidth=1.8*scale, carLength=4.8*scale;
    if(selected){
      ctx.beginPath();ctx.ellipse(0,carLength/2,carWidth*.98,carLength*.74,0,0,Math.PI*2);
      ctx.strokeStyle='#ffe4a9';ctx.lineWidth=2;ctx.stroke();
    }
    ctx.beginPath();ctx.roundRect(-carWidth/2,0,carWidth,carLength,Math.max(1,carWidth*.2));
    ctx.fillStyle=selected?'#fb924a':pos[4]<.1?'#e6d7ae':'#a8d5dc';ctx.fill();
    ctx.strokeStyle=selected?'#7b3e20':'#283b38';ctx.lineWidth=.75;ctx.stroke();
    ctx.fillStyle=selected?'#773f24':'#4e676c';ctx.fillRect(-carWidth*.36,carLength*.22,carWidth*.72,carLength*.29);
    ctx.restore();
  }
  const focusPos=at(samples,t);
  const phase=lamps[signals[focus.signalIndex]] || ['Unknown','#939c94'];
  return {focusPos,phase,stopped,moving};
}

export async function showJunction(onLocate) {
  modal('Kajang junction replay','<div class="dialog-body">Loading SUMO trajectories…</div>');
  const dialog=$('#dialog');
  let data;
  try {
    data=await (dataPromise ||= fetchJSON('/diagnostics/sumo-junction-replay.json'));
  } catch (err) {
    dataPromise=null;
    if(dialog.open)modal('Kajang junction replay','<div class="dialog-body">The trajectory file could not be loaded.</div>');
    return;
  }
  if(!dialog.open || !dialog.textContent.includes('Loading SUMO trajectories'))return;
  modal('Kajang junction replay', `<section id="junction-replay" class="jn">
    <div class="jn-heading"><div><h3>Jalan Wan Siew × Jalan Kajang Raya</h3><p>Four approaches · Kajang, Selangor</p></div>
    <label>Boundary demand<select id="junction-case"><option value="baseline">Baseline</option><option value="bus_lane">Kajang bus lane</option></select></label></div>
    <div class="jn-scene"><canvas role="img" aria-label="Four-arm SUMO junction showing measured vehicle movements and signal states"></canvas>
      <div class="jn-compass">↑ N</div><div class="jn-scale">25 m</div>
      <div class="jn-stamp"><span>Model time · MYT</span><b id="jn-clock"></b></div>
    </div>
    <div class="jn-controls"><button id="junction-play" type="button" aria-label="Pause junction replay"></button>
      <input type="range" step="0.5" id="junction-seek" aria-label="Junction replay time">
      <button id="junction-speed" type="button" title="Playback speed">4×</button>
      <button id="junction-turn" type="button" title="Restart queue and turn">${icon('rotate-ccw',15)}<span>Replay turn</span></button></div>
    <div class="jn-detail"><span class="jn-car-key"></span><div><strong id="jn-car"></strong><small id="jn-route"></small></div>
      <div id="jn-status"></div></div>
    <div class="jn-metrics"><div><small>Selected speed</small><strong id="jn-speed"></strong></div>
      <div><small>Selected signal</small><strong id="jn-light"></strong></div><div><small>Stopped in view</small><strong id="jn-queued"></strong></div>
      <div><small>Mean wait · all cars</small><strong id="jn-wait"></strong></div></div>
    <details class="jn-source"><summary>Regional demand and replay sources</summary><div id="jn-provenance"></div></details>
    </section>`);
  const host=$('#junction-replay'), canvas=host.querySelector('canvas'), seek=$('#junction-seek');
  let run, t, play=true, speed=4, last=performance.now(), frame=0;
  const close=()=>cancelAnimationFrame(frame);
  dialog.addEventListener('close',close,{once:true});
  function clock() {
    const {focusPos,phase,stopped}=paint(canvas,data,run,t);
    seek.value=t;$('#jn-clock').textContent=time(t);
    $('#jn-speed').textContent=focusPos?num(focusPos[4]*3.6,1)+' km/h':'Outside view';
    $('#jn-light').innerHTML=`<i style="--lamp:${phase[1]}"></i>${phase[0]}`;
    $('#jn-queued').textContent=num(stopped);
    $('#jn-status').textContent=!focusPos?'Outside view':focusPos[4]<.1?'Queued':t>=run.focus.exit?'Exiting':t>=run.focus.turn?'Turning':t<run.focus.wait?'Approaching':'Advancing';
    const scale=Math.min(canvas.clientWidth/162,canvas.clientHeight/110);
    host.querySelector('.jn-scale').style.width=scale*25+'px';
    host.dataset.vehicle=run.focus.id;host.dataset.second=t.toFixed(2);host.dataset.state=$('#jn-status').textContent;
  }
  function playback(next) {
    play=next;last=performance.now();
    $('#junction-play').setAttribute('aria-label',play?'Pause junction replay':'Play junction replay');
    $('#junction-play').innerHTML=icon(play?'pause':'play',17);
  }
  function select() {
    run=data.cases[$('#junction-case').value];t=run.focus.wait-3;
    seek.min=run.start;seek.max=run.end;
    $('#jn-car').textContent='Car '+run.focus.id+' · '+direction[run.focus.direction];
    $('#jn-route').textContent=run.focus.fromStreet+' → '+run.focus.toStreet;
    $('#jn-wait').textContent=num(run.meanWaitingSeconds,1)+' s';
    const region=run.inputCorridors.map(id => id.split('--')[0].split('-').map(s=>s[0].toUpperCase()+s.slice(1)).join(' ')).join(', ');
    $('#jn-provenance').innerHTML=`<p>${num(run.vehiclesScheduled15min)} cars entered the 15-minute demand schedule. ${num(run.vehiclesFinished)} completed their route. Selected car ${esc(run.focus.id)} spent ${num(run.focus.stoppedSeconds,1)} s stopped near the junction.</p>
    <p>Boundary demand takes ${num(100*run.boundaryShare,1)}% of the regional morning inflow from ${esc(region)} into Kajang. The local test splits arrivals equally across approaches and assumes 50% straight, 25% left and 25% right. The bus-lane case changes incoming demand while keeping the local lane geometry and signals fixed.</p>
    <p>SUMO 1.29.0 · seed 2025 · measured simulation positions every 0.5 s. Signal timing is generated from OpenStreetMap topology dated 1 January 2025. Regional run <code>${esc(run.regionalRunId)}</code>.</p>
    <p><a href="https://www.openstreetmap.org/node/1496340531" target="_blank" rel="noreferrer">OpenStreetMap junction ↗</a>${typeof onLocate==='function'?' · <button type="button" id="jn-locate">Locate on regional map</button>':''}</p>`;
    $('#jn-locate')?.addEventListener('click',()=>{dialog.close();onLocate(data.coordinates,run.inputCorridors)});
    playback(true);clock();
  }
  $('#junction-case').onchange=select;
  $('#junction-play').onclick=()=>{if(t>=run.end)t=run.start;playback(!play);clock()};
  $('#junction-speed').onclick=()=>{speed=({1:2,2:4,4:1})[speed];$('#junction-speed').textContent=speed+'×'};
  $('#junction-turn').onclick=()=>{t=run.focus.wait-3;playback(true);clock()};
  seek.oninput=()=>{t=Number(seek.value);playback(false);clock()};
  function animate(now) {
    if(!host.isConnected || !dialog.open)return;
    if(play){t=Math.min(run.end,t+Math.min(.25,(now-last)/1000)*speed);if(t>=run.end)playback(false)}
    last=now;
    if(play || canvas.clientWidth!==canvas._w || canvas.clientHeight!==canvas._h){clock();canvas._w=canvas.clientWidth;canvas._h=canvas.clientHeight}
    frame=requestAnimationFrame(animate);
  }
  select();frame=requestAnimationFrame(animate);
}
