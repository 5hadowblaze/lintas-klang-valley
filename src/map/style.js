const font = ['regular'];
const zoomStops = (...stops) => ['interpolate', ['linear'], ['zoom'], ...stops];
const kinds = (...values) => ['in', ['get', 'kind'], ['literal', values]];
const label = ['coalesce', ['get', 'name:en'], ['get', 'name'], ''];
const empty = {type:'FeatureCollection', features:[]};
export const featureCollection = features => ({type:'FeatureCollection',features});
export const lineFeature = (coordinates,properties={}) => ({type:'Feature',properties,geometry:{type:'LineString',coordinates}});
export const pointFeature = (coordinates,properties={}) => ({type:'Feature',properties,geometry:{type:'Point',coordinates}});

const places = [
  ['Kuala Lumpur',101.69,3.151,1], ['Petaling Jaya',101.616,3.102,2],
  ['Klang',101.451,3.046,2], ['Shah Alam',101.519,3.076,2],
  ['Putrajaya',101.685,2.924,2], ['Rawang',101.575,3.321,3],
  ['Selayang',101.654,3.243,3], ['Subang Jaya',101.587,3.046,3],
  ['Ampang Jaya',101.766,3.15,3], ['Kajang',101.792,2.99,2],
  ['Cyberjaya',101.652,2.921,3], ['Banting',101.499,2.813,3],
  ['Sepang',101.749,2.694,3], ['Port Klang',101.392,3.002,3],
  ['Kuala Langat',101.48,2.868,4], ['Semenyih',101.844,2.951,3],
  ['Kuala Lumpur Intl.',101.709,2.745,4], ['Strait of Malacca',101.245,2.886,5]
];
export const regionalPlaces = featureCollection(places.map(([name,lon,lat,rank])=>pointFeature([lon,lat],{name,rank})));
const vector = (id, sourceLayer, type, paint, rest={}) => ({id,source:'base','source-layer':sourceLayer,type,paint,...rest});
const styled = (id,source,type,paint,rest={}) => ({id,source,type,paint,...rest});
const roadWidth = zoomStops(7,0.55,10,1.2,12,2.3,15,4.2,19,15);
const roadCase = zoomStops(7,1.35,10,2.25,12,3.7,15,6.2,19,18);
const lineLayout = {'line-cap':'round','line-join':'round'};
const textPaint = {'text-color':'#394e4d','text-halo-color':'#faf8ea','text-halo-width':1.6,'text-halo-blur':0.3};

export function cityStyle(origin, hasBuildings=true, hasAccess=false) {
  const archive = name => 'pmtiles://' + origin + '/city/' + name + '.pmtiles';
  const sources = {
    base:{type:'vector',url:archive('klang-valley'),attribution:'© <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a> · <a href="https://protomaps.com" target="_blank">Protomaps</a>'},
    relief:{type:'raster-dem',tiles:[archive('relief')+'/{z}/{x}/{y}'],bounds:[100.91,2.42,102.11,3.67],tileSize:512,minzoom:0,maxzoom:11,encoding:'terrarium',attribution:'© <a href="https://mapterhorn.com/attribution" target="_blank">Mapterhorn</a>'},
    places:{type:'geojson',data:regionalPlaces},
    context:{type:'geojson',data:origin+'/city/regional-context.geojson',maxzoom:9,tolerance:1.5},
    ...Object.fromEntries(['stops','routes','boundary','links','zones','selection','drawing','fleet','counts','structures','change-links'].map(k=>[k,{type:'geojson',data:empty}]))
  };
  sources.elevation={...sources.relief};
  if (hasAccess) sources.access = {type:'vector',url:archive('access')};
  sources.selection.tolerance=0;
  if (hasBuildings) sources.footprints = {type:'vector',url:archive('buildings'),attribution:'© <a href="https://overturemaps.org/attribution/" target="_blank">Overture Maps</a>'};
  return {version:8,sources,terrain:{source:'elevation',exaggeration:1},glyphs:origin+'/city/fonts/{fontstack}/{range}.pbf',
    light:{anchor:'map',color:'#fffdfa',intensity:0.36,position:[1.5,220,38]}, 
    layers:[
      {id:'sea',type:'background',paint:{'background-color':'#c4d8d7'}},
      styled('context-land','context','fill',{'fill-color':'#eeeae0'},{filter:['==',['get','kind'],'earth']}),
      styled('context-cover','context','fill',{'fill-color':'#c8d3bc'},{filter:['==',['get','kind'],'landcover']}),
      styled('context-water','context','fill',{'fill-color':'#b5d0d0'},{filter:['all',['==',['get','kind'],'water'],['==',['geometry-type'],'Polygon']]}),
      styled('context-roads','context','line',{'line-color':'#d5cbb8','line-width':1.4},{filter:['==',['get','kind'],'roads']}),
      vector('earth','earth','fill',{'fill-color':'#eeeae0'}),
      vector('cover','landcover','fill',{'fill-color':['match',['get','kind'],'forest','#bac8ac','scrub','#cbd4ba','farmland','#dce1cc','urban_area','#e5e1d7','#e8e7da']}),
      vector('use','landuse','fill',{'fill-color':['match',['get','kind'],
        ['forest','wood','nature_reserve','protected_area'],'#bbcbb0',
        ['park','grass','grassland','golf_course','recreation_ground','garden','national_park','village_green','pitch','meadow','cemetery'],'#cad7bb',
        ['farmland','farmyard','orchard','scrub','heath'],'#d9dfc6',
        ['industrial','commercial','retail','residential','quarry','railway'],'#deded5',
        ['hospital','school','university','college'],'#e6dfcd',
        ['aerodrome','runway','taxiway'],'#d1d2c8','#e6e4d7'],'fill-opacity':0.92}),
      styled('relief-shade','relief','hillshade',{'hillshade-exaggeration':0.36,'hillshade-shadow-color':'#6d7c63','hillshade-highlight-color':'#fffdf0','hillshade-accent-color':'#a4b290'}),
      vector('water','water','fill',{'fill-color':'#b5d0d0'}, {filter:['==',['geometry-type'],'Polygon']}),
      vector('water-line','water','line',{'line-color':'#aac9ca','line-width':zoomStops(8,1,13,2.6,18,6)}, {filter:['==',['geometry-type'],'LineString']}),
      vector('minor-roads','roads','line',{'line-color':'#fffdf7','line-width':zoomStops(10,.5,12,.9,15,2.8,19,10)},
        {minzoom:9,filter:kinds('minor_road','other','path'),layout:lineLayout}),
      vector('main-roads-case','roads','line',{'line-color':'#c4bcaa','line-width':roadCase,'line-opacity':0.9},
        {filter:kinds('highway','major_road'),layout:lineLayout}),
      vector('main-roads','roads','line',{'line-color':['match',['get','kind'],'highway','#faf4db','#fffaf0'],'line-width':roadWidth},
        {filter:kinds('highway','major_road'),layout:lineLayout}),
      vector('tracks','roads','line',{'line-color':'#748882','line-opacity':0.8,'line-width':zoomStops(7,.7,12,1.2,16,2.2),'line-dasharray':[4,2]},
        {filter:kinds('rail'),minzoom:7}),
      styled('boundary-outline','boundary','line',{'line-color':'#7a8c76','line-width':1.1,'line-dasharray':[4,4],'line-opacity':.55}),
      styled('roads-model','links','line',{'line-color':'#d98348','line-width':zoomStops(8,1.3,12,2.2,16,3.2),'line-opacity':.47},{layout:{...lineLayout,visibility:'none'}}),
      styled('traffic-difference','change-links','line',{
        'line-color':['case',['<',['get','delta'],0],'#147b83',['>',['get','delta'],0],'#be502b','#8c958d'],
        'line-width':['interpolate',['linear'],['abs',['get','delta']],0,.85,.001,2,10,2.8,100,4.3,1000,6.5],
        'line-opacity':['case',['==',['get','delta'],0],.47,.96],
        'line-offset':zoomStops(7,.7,12,1,16,1.5)
      },{layout:{...lineLayout,visibility:'none'}}),
      styled('bus-routes','routes','line',{'line-color':'#c97c40','line-width':zoomStops(8,1.1,12,1.9,16,3),'line-opacity':zoomStops(8,.38,12,.55,16,.8)}, {filter:['==',['get','mode'],'bus'],layout:lineLayout,minzoom:11}),
      styled('rail-casing','routes','line',{'line-color':'#fcfaf1','line-opacity':.85,'line-width':zoomStops(6,2.2,9,3.5,12,4.2,16,5.3)}, {filter:['==',['get','mode'],'rail'],layout:lineLayout}),
      styled('rail-routes','routes','line',{'line-color':['get','tint'],'line-opacity':.92,'line-width':zoomStops(6,1.15,9,1.8,12,2.3,16,3.6)}, {filter:['==',['get','mode'],'rail'],layout:lineLayout}),
      styled('viaducts','structures','line',{'line-color':'#88938b','line-width':zoomStops(13,1.8,16,3.7,19,12),'line-opacity':.6},{minzoom:13,filter:['==',['get','structure'],'viaduct']}),
      styled('cutaway-tracks','structures','line',{'line-color':'#4f63a0','line-width':3.8,'line-dasharray':[3,1.7]},{minzoom:12,filter:['==',['get','structure'],'tunnel'],layout:{visibility:'none'}}),
      ...(hasAccess?[
        styled('walking-links','access','line',{'line-color':['case',['==',['get','steps'],1],'#a67963','#448165'],'line-width':zoomStops(10,1,15,2.2,19,4.5),'line-opacity':.84},{'source-layer':'access',filter:['==',['get','walk'],1],layout:{...lineLayout,visibility:'none'}}),
        styled('cycling-links','access','line',{'line-color':'#308c95','line-width':zoomStops(10,1.2,15,2.4,19,4.8),'line-opacity':.9},{'source-layer':'access',filter:['==',['get','cycle'],1],layout:{...lineLayout,visibility:'none'}})
      ]:[]),
      ...(!hasBuildings ? [vector('buildings','buildings','fill-extrusion',{'fill-extrusion-color':'#e2ddd0','fill-extrusion-height':['coalesce',['get','height'],7],'fill-extrusion-base':['coalesce',['get','min_height'],0],'fill-extrusion-vertical-gradient':true},{minzoom:12,filter:kinds('building','building_part')})] :
        [styled('buildings','footprints','fill-extrusion',{'fill-extrusion-color':['match',['get','heightSource'],'imputed','#ddd9cc','#ded8c9'],'fill-extrusion-height':['get','height'],'fill-extrusion-base':['get','base'],'fill-extrusion-vertical-gradient':true},{'source-layer':'buildings',minzoom:12})]),
      styled('count-points','counts','circle',{'circle-radius':4.5,'circle-color':'#a94521','circle-stroke-width':1.5,'circle-stroke-color':'#fff'},{layout:{visibility:'none'}}),
      styled('network-stops','stops','circle',{'circle-radius':zoomStops(9,1.3,12,2.8,17,4.3),'circle-color':'#fffdf7','circle-stroke-width':zoomStops(9,.7,12,1.3,16,1.5),'circle-stroke-color':['case',['==',['get','mode'],'bus'],'#b97140','#455c86']},{filter:['any',['==',['get','mode'],'rail'],['>=',['zoom'],15]],minzoom:10}),
      styled('sel-line-casing','selection','line',{'line-color':'#fff9e9','line-width':6.6},{filter:['all',['==',['geometry-type'],'LineString'],['!=',['get','schematic'],true]],layout:lineLayout}),
      styled('sel-line','selection','line',{'line-color':'#ed7435','line-width':3.8},{filter:['all',['==',['geometry-type'],'LineString'],['!=',['get','schematic'],true]],layout:lineLayout}),
      styled('sel-schematic','selection','line',{'line-color':'#93674b','line-width':2.7,'line-dasharray':[3,2]},{filter:['==',['get','schematic'],true],layout:lineLayout}),
      styled('sel-point','selection','circle',{'circle-radius':7.5,'circle-color':'#e96e32','circle-stroke-color':'#fff9ef','circle-stroke-width':2.5},{filter:['==',['geometry-type'],'Point']}),
      styled('draw-polygon','drawing','fill',{'fill-color':'#d98139','fill-opacity':.2},{filter:['==',['geometry-type'],'Polygon']}),
      styled('draw-line','drawing','line',{'line-color':'#d96428','line-width':3,'line-dasharray':[2,1]},{filter:['!=',['geometry-type'],'Point']}),
      styled('draw-points','drawing','circle',{'circle-radius':4.5,'circle-color':'#fff9ec','circle-stroke-width':2,'circle-stroke-color':'#d96428'},{filter:['==',['geometry-type'],'Point']}),
      styled('fleet-points','fleet','circle',{'circle-radius':zoomStops(8,1.65,13,2.9,15,3.1,16,0),'circle-color':['get','tint'],'circle-stroke-color':'#fffef6','circle-stroke-width':zoomStops(8,.5,15,.8,16,0)},{maxzoom:16}),
      styled('region-labels','places','symbol',textPaint,{maxzoom:12.2,layout:{'text-field':['get','name'],'text-font':font,'text-size':['match',['get','rank'],1,17,2,13,5,12,11],'text-letter-spacing':.03,'text-anchor':'bottom','text-offset':[0,-.32],'symbol-sort-key':['get','rank'],'text-padding':4,'text-max-width':12}}),
      vector('place-labels','places','symbol',textPaint,{minzoom:11,filter:kinds('locality','neighbourhood','neighborhood','macrohood'),layout:{'text-field':label,'text-font':font,'text-size':zoomStops(11,11.5,15,15),'text-max-width':11,'text-transform':'uppercase','text-letter-spacing':.08,'symbol-sort-key':['coalesce',['get','min_zoom'],13]}}),
      vector('street-labels','roads','symbol',{'text-color':'#65716e','text-halo-color':'#f4f1e8','text-halo-width':1.25},{minzoom:14,filter:kinds('highway','major_road','minor_road'),layout:{'text-field':label,'text-font':font,'text-size':10.2,'symbol-placement':'line','symbol-spacing':280,'text-max-angle':35}}),
      styled('stop-labels','stops','symbol',{'text-color':'#304863','text-halo-color':'#f8f7ec','text-halo-width':1.6},{minzoom:13,layout:{'text-field':['get','name'],'text-font':font,'text-size':11,'text-anchor':'left','text-offset':[.6,.1],'symbol-sort-key':['case',['==',['get','mode'],'rail'],1,2],'text-max-width':10}}),
      styled('zone-hit','zones','circle',{'circle-radius':10,'circle-opacity':0})
    ]};
}
