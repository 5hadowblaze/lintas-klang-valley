// Generate original metre-based landmark LODs and normalized mobility meshes.
// npm install --prefix scripts/city-tools && node scripts/city_landmarks.mjs
import * as THREE from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {createRequire} from 'node:module';
import {fileURLToPath,pathToFileURL} from 'node:url';
import fs from 'node:fs/promises';
const resolveTools=createRequire(process.env.CITY_GLTF_TOOLS||new URL('./city-tools/package.json',import.meta.url));
const {Document,NodeIO}=await import(pathToFileURL(resolveTools.resolve('@gltf-transform/core')));
const {dedup,prune,weld}=await import(pathToFileURL(resolveTools.resolve('@gltf-transform/functions')));
const output=fileURLToPath(new URL('../public/city/',import.meta.url));
const landmarkOrigin=[101.708,3.152],towerPoints=[[101.711425,3.157605],[101.712156,3.158233],[101.703758,3.152860],[101.700681,3.141611]];
const mc=([lng,lat])=>({x:(lng+180)/360,y:(1-Math.log(Math.tan(Math.PI/4+lat*Math.PI/360))/Math.PI)/2,m:1/(40030228.884*Math.cos(lat*Math.PI/180))});
const silver='#b1c2c3',glass='#729196',cream='#cdd0bf';
function tube(group,x,y,bottom,top,r0,r1,color,sides=16,rotation=0){
  const g=new THREE.CylinderGeometry(r1,r0,top-bottom,sides);
  g.rotateX(Math.PI/2);
  const mesh=new THREE.Mesh(g,new THREE.MeshLambertMaterial({color}));
  mesh.position.set(x,y,(top+bottom)/2);mesh.rotation.z=rotation;group.add(mesh);
  return mesh;
}
function vector(point,origin){
  const u=mc(point),m=origin.m;
  return [(u.x-origin.x)/m,(origin.y-u.y)/m];
}
function landmarks(){
  const group=new THREE.Group(),origin=mc(landmarkOrigin);
  const p=towerPoints.map(point=>vector(point,origin));
  for(const [x,y] of p.slice(0,2)){
    const tiers=[[0,36,25,24],[36,166,24,22],[166,245,22,21],[245,294,20,18.5],[294,325,18,16],
      [325,354,15.5,13],[354,379,12.5,9],[379,400,9,5],[400,412,4,2],[412,452,1.65,.15]];
    for(const [lo,hi,r0,r1] of tiers)tube(group,x,y,lo,hi,r0,r1,lo>378?silver:glass,16);
    for(let h=42;h<357;h+=12){
      const [lo,hi,r0,r1]=tiers.find(t=>h>=t[0]&&h<t[1]);
      const r=r0+(r1-r0)*(h-lo)/(hi-lo)+.6;
      tube(group,x,y,h,h+1.6,r,r,silver,16);
    }
  }
  const bridgeDelta=[p[1][0]-p[0][0],p[1][1]-p[0][1]];
  const bridge=new THREE.Mesh(new THREE.BoxGeometry(Math.hypot(...bridgeDelta),6.2,9.5),new THREE.MeshLambertMaterial({color:silver}));
  bridge.position.set((p[1][0]+p[0][0])/2,(p[1][1]+p[0][1])/2,172);
  bridge.rotation.z=Math.atan2(bridgeDelta[1],bridgeDelta[0]);group.add(bridge);
  const [kx,ky]=p[2];
  for(const [lo,hi,r0,r1,c] of [[0,265,13,8.4,cream],[265,284,8.4,22,silver],[284,305,22,26,glass],[305,321,26,18,glass],[321,336,18,10,silver],[336,368,6.2,3.6,cream],[368,421,2.8,.3,silver]])
    tube(group,kx,ky,lo,hi,r0,r1,c);
  const [mx,my]=p[3];
  const mer=tube(group,mx,my,0,485,48,33,'#789d9e',5,.45);
  mer.scale.x=.76;
  tube(group,mx+3,my+6,485,525,32,19,'#7caaad',5,.45).scale.x=.76;
  tube(group,mx+8,my+12,525,553,18,4.7,'#97babb',5,.45);
  tube(group,mx+12,my+19,553,679,3.6,.4,silver,8);
  for (const object of group.children){
    let nearest=0;
    for(let i=1;i<p.length;i++)if(Math.hypot(object.position.x-p[i][0],object.position.y-p[i][1])<Math.hypot(object.position.x-p[nearest][0],object.position.y-p[nearest][1]))nearest=i;
    object.userData.tower=nearest;object.userData.baseZ=object.position.z;
  }
  return group;
}

const yUp=new THREE.Matrix4().makeRotationX(-Math.PI/2);
const io=new NodeIO();
function build(){
  const doc=new Document(),buffer=doc.createBuffer(),scene=doc.createScene('Klang Valley');
  const materials=new Map();
  function material(name,color){
    if(!materials.has(name))materials.set(name,doc.createMaterial(name).setBaseColorFactor([color.r,color.g,color.b,1]).setMetallicFactor(0).setRoughnessFactor(.85));
    return materials.get(name);
  }
  function attribute(name,type,array){return doc.createAccessor(name).setType(type).setArray(array).setBuffer(buffer);}
  function primitive(geometries,material){
    const geo=mergeGeometries(geometries);
    const prim=doc.createPrimitive().setMaterial(material)
      .setAttribute('POSITION',attribute('Position','VEC3',geo.attributes.position.array))
      .setAttribute('NORMAL',attribute('Normal','VEC3',geo.attributes.normal.array));
    if(geo.attributes.color)prim.setAttribute('COLOR_0',attribute('Tint','VEC3',geo.attributes.color.array));
    return prim;
  }
  return {doc,scene,primitive,material};
}
function geometry(object){
  object.updateMatrix();
  const g=object.geometry.index?object.geometry.toNonIndexed():object.geometry.clone();
  g.applyMatrix4(object.matrix);g.applyMatrix4(yUp);g.deleteAttribute('uv');
  return g;
}
async function outputDocument(pkg,name){
  const {doc}=pkg;
  await doc.transform(weld(),dedup(),prune());
  const bytes=await io.writeBinary(doc);
  await fs.writeFile(output+name,bytes);
  console.log(name,bytes.length+' bytes',doc.getRoot().listMeshes().length+' reusable meshes');
}
const land=build(),groups=[new Map(),new Map(),new Map(),new Map()];
const names=['Petronas Tower 1','Petronas Tower 2','Kuala Lumpur Tower','Merdeka 118'];
for(const obj of landmarks().children){
  const index=obj.userData.tower,groupsByColor=groups[index],color=obj.material.color.getHexString();
  if(!groupsByColor.has(color))groupsByColor.set(color,[]);
  groupsByColor.get(color).push(geometry(obj));
}
for(const [tower,materials] of groups.entries()){
  const mesh=land.doc.createMesh(names[tower]);
  for(const [hex,geos] of materials)mesh.addPrimitive(land.primitive(geos,land.material(hex,new THREE.Color('#'+hex))));
  land.scene.addChild(land.doc.createNode(names[tower]).setExtras({tower}).setMesh(mesh));
}
await outputDocument(land,'landmarks.glb');

const fleet=build(),white=fleet.material('Instance tint',new THREE.Color(1,1,1));
const meshPart=(geom,x,y,z,color)=>{
  const obj=new THREE.Mesh(geom);obj.position.set(x,y,z);
  const g=geometry(obj),c=new THREE.Color(color),rgb=[];
  for(let i=0;i<g.attributes.position.count;i++)rgb.push(c.r,c.g,c.b);
  g.setAttribute('color',new THREE.Float32BufferAttribute(rgb,3));return g;
};
const box=(w,l,h,x,y,z,color='#ffffff')=>meshPart(new THREE.BoxGeometry(w,l,h),x,y,z,color);
function ellipsoid(w,l,h,x,y,z,color){
  const g=new THREE.SphereGeometry(.5,10,7);g.rotateX(Math.PI/2);g.scale(w,l,h);return meshPart(g,x,y,z,color);
}
function wheel(x,y,r,h){
  const g=new THREE.CylinderGeometry(r,r,h,10);g.rotateZ(Math.PI/2);
  return meshPart(g,x,y,-.5+r,'#454d51');
}
function fourWheels(r=.13){return [-.445,.445].flatMap(x=>[-.32,.32].map(y=>wheel(x,y,r,.11)));}
const vehicle={
  saloon:[box(.94,1,.43,0,0,-.115),ellipsoid(.87,.65,.53,0,-.06,.185,'#aabac7'),...fourWheels()],
  transit:[box(.97,1,.54,0,0,-.12),box(.95,.96,.25,0,0,.27,'#657d88'),box(.99,.99,.065,0,0,.43),
    box(.64,.27,.07,0,-.13,.495,'#d4d7d5'),...[-.38,-.18,.02,.22,.42].map(y=>box(.97,.016,.25,0,y,.27)),...fourWheels(.09)],
  train:[...[-.332,0,.332].flatMap(y=>[box(.98,.316,.55,0,y,-.12),box(.94,.312,.23,0,y,.27,'#8ba3aa'),
    box(.97,.317,.07,0,y,.42),box(.64,.095,.07,0,y+.025,.47,'#c7d1d0')]),
    box(.58,.04,.34,0,-.166,.04,'#697579'),box(.58,.04,.34,0,.166,.04,'#697579')],
  bicycle:[wheel(0,-.305,.193,.12),wheel(0,.305,.193,.12),box(.12,.60,.12,0,0,-.15,'#d1d9d7'),
    ellipsoid(.75,.31,.42,0,.02,.055,'#ffffff'),ellipsoid(.39,.15,.20,0,.11,.36,'#f3dbad'),
    box(1,.07,.04,0,.27,.07,'#5c6264')],
  truck:[box(.88,.91,.09,0,0,-.27),box(.95,.65,.75,0,-.155,.095),box(.90,.29,.58,0,.35,-.015),box(.92,.29,.12,0,.35,.31,'#a4bec7'),...fourWheels(.14)],
  van:[box(.97,.98,.67,0,-.008,-.025),box(.92,.68,.20,0,-.13,.405),box(.90,.265,.14,0,.345,.31,'#a4bec7'),...fourWheels(.13)],
  rider:[wheel(0,-.32,.14,.18),wheel(0,.32,.14,.18),box(.4,.64,.16,0,0,-.20),
    ellipsoid(.72,.35,.49,0,-.045,.07,'#d6dedc'),ellipsoid(.55,.23,.27,0,.035,.36,'#eee8cb')],
  person:[box(.26,.43,.52,-.19,0,-.24,'#afbdbd'),box(.26,.43,.52,.19,0,-.24,'#afbdbd'),
    ellipsoid(.88,.8,.40,0,0,.125,'#ffffff'),ellipsoid(.58,.65,.20,0,0,.39,'#e3decc')],
  wheelchair:[wheel(-.37,0,.30,.12),wheel(.37,0,.30,.12),box(.68,.66,.19,0,.05,-.11),
    box(.69,.13,.42,0,-.22,.075),ellipsoid(.52,.38,.49,0,-.03,.12,'#d4d9d0'),ellipsoid(.42,.32,.21,0,-.03,.39,'#e3decc')]
};
for(const [name,parts] of Object.entries(vehicle)){
  const model=fleet.doc.createMesh(name).addPrimitive(fleet.primitive(parts,white));
  fleet.scene.addChild(fleet.doc.createNode(name).setExtras({profile:name}).setMesh(model));
}
await outputDocument(fleet,'fleet.glb');
