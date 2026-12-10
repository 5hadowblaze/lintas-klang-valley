import { peopleSelector, peakButtons } from './people-view.js';
import { sitePath } from './paths.js';
import { icon, button, iconButton } from './ui.js';
export const shell = `
<header class="mast">
  <a class="brand" href="${sitePath('/')}" aria-label="Lintas home"><img src="${sitePath('/mark.svg')}" alt=""><strong>Lintas</strong></a><span class="divider"></span><span class="atlas-name">Mobility atlas</span>
  <nav aria-label="Workspace"><button data-nav="explore" class="active">${icon('map')}Explore</button><button data-nav="scenarios">${icon('git-branch')}Scenarios</button><button data-nav="evidence">${icon('database')}Evidence</button></nav>
  <div class="mast-end">${button('export', 'download', 'Export', 'class="outline small"')}${iconButton('about', 'circle-help', 'About this atlas')}</div>
</header>
<main>
 <aside id="panel" aria-label="Analysis panel"><div id="panel-body"></div><div class="side-foot">${icon('layers-3', 15)}<span id="run-status">Preparing regional replay</span></div></aside>
 <section class="workspace" aria-label="Regional map and replay">
 <div class="map-box">
  <div id="maps"><div id="map-main" class="map-pane" aria-label="Klang Valley map"></div><div id="map-other" class="map-pane" aria-label="Scenario comparison map" hidden></div></div>
  <div class="map-tools"><div class="search-wrap"><label class="search">${icon('search', 17)}<input id="place-search" type="search" placeholder="Find a place or station" aria-label="Find a place or station" autocomplete="off"><kbd>/</kbd></label><div id="matches" hidden></div></div><div class="map-mode">${button('toggle-layers', 'layers', 'Layers', 'class="map-button"')}${button('toggle-compare', 'columns-2', 'Compare', 'class="map-button"')}</div></div>
  <div class="people-control">${peopleSelector()}</div>
  <div id="people-quick" hidden>
    <button type="button" class="quick-details" data-action="people-details" aria-label="See all journeys for this selection"><span><b class="quick-name"></b><small class="quick-period"></small></span><span class="quick-more">Details ${icon('chevron-right',14)}</span></button>
    <div class="quick-route" hidden><span></span><b></b></div>
    ${peakButtons()}
  </div>
  <div id="layer-pop" hidden></div><div id="compare-labels" hidden><b>Baseline</b><b>Scenario</b></div>
  <div id="map-message" role="status"></div><div id="drawing-bar" hidden>Click the map to add vertices. ${button('finish-draw', 'check', 'Finish')}${iconButton('cancel-draw', 'x', 'Cancel drawing')}</div>
  <div class="camera-tools"><div class="camera-strip">${iconButton('zoom-in', 'plus', 'Zoom in')}${iconButton('zoom-out', 'minus', 'Zoom out')}<span></span>${iconButton('reset', 'scan', 'Fit region')}${iconButton('orbit', 'rotate-cw', 'Orbit map')}</div><button class="camera-view" data-action="view" title="Toggle overhead and pitched view">3D</button></div>
  <div class="map-bottom"><button class="show-panel" data-action="panel">${icon('panel-left')}<span>Inspector</span></button><button class="case-launch" data-action="go-scenarios">${icon('sliders-horizontal',16)}Build network</button><div id="map-legend"></div></div>
  <div id="selection" hidden></div>
 </div>
 <footer class="playback">
  <div class="play-left"><button data-action="play" id="play" aria-label="Pause replay"></button><div class="clock-box"><strong id="clock">08:00</strong><span>MYT · UTC+8</span></div></div>
  <div class="timeline"><div class="timeline-head"><span><i></i><b id="period-label">Morning peak</b></span><button data-action="clock-mode" id="clock-mode">Baseline replay ${icon('chevron-down', 13)}</button></div>
   <input type="range" id="scrub" min="0" max="1439" value="480" step="1" aria-label="Time of day"><div class="ticks"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div></div>
  <button data-action="speed" class="speed" id="speed">1×</button>
 </footer>
 </section>
</main>`;
