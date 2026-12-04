import * as THREE from 'three';
import {sitePath} from '../paths.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {MercatorCoordinate} from 'maplibre-gl';
import {palette} from './mobility.js';

const landmarkOrigin=[101.708,3.152];
const mc=point=>MercatorCoordinate.fromLngLat(point);
const towerPoints=[[101.711425,3.157605],[101.712156,3.158233],[101.703758,3.152860],[101.700681,3.141611]];
const dims={
  car:[1.84,4.45,1.36],taxi:[1.83,4.54,1.43],motorcycle:[.65,2.02,1.1],
  bus:[2.55,11.5,3.1],rail:[2.78,62,3.45],van:[1.96,5.15,2.4],
  freight:[2.5,8.1,3.45],lorry:[2.55,9.1,3.7],cycle:[.55,1.7,1.18],
  walk:[.47,.4,1.7],wheelchair:[.72,1.05,1.32],micromobility:[.45,1.15,1.5]
};
const profiles={car:'saloon',taxi:'saloon',bus:'transit',rail:'train',freight:'truck',lorry:'truck',van:'van',
  motorcycle:'rider',cycle:'bicycle',micromobility:'rider',walk:'person',wheelchair:'wheelchair'};
function vector(point,origin){
  const u=mc(point),m=origin.meterInMercatorCoordinateUnits();
  return [(u.x-origin.x)/m,(origin.y-u.y)/m];
}
function release(obj){
  const geos=new Set(),mats=new Set();
  obj?.traverse(child=>{
    if(child.geometry)geos.add(child.geometry);
    for(const mat of [].concat(child.material||[]))mats.add(mat);
  });
  for(const g of geos)g.dispose();
  for(const m of mats)m.dispose();
}

// Two triangles per side of each mapped rail span. The running surface and
// train bodies share the same local, schematic 8 m ground-relative offset.
function guideway(data,map,origin){
  const verts=[],inds=[],bounds=map.getBounds();
  for(const f of data.features){
    if(f.properties.structure!=='viaduct')continue;
    const pts=f.geometry.coordinates;
    for(let i=1;i<pts.length;i++){
      const a=pts[i-1],b=pts[i];
      if(!bounds.contains(a)&&!bounds.contains(b))continue;
      const [x,y]=vector(a,origin),[xx,yy]=vector(b,origin),dx=xx-x,dy=yy-y,len=Math.hypot(dx,dy);
      if(len<.05)continue;
      const nx=-dy/len*2.05,ny=dx/len*2.05,za=(map.queryTerrainElevation(a)||0)+8,zb=(map.queryTerrainElevation(b)||0)+8;
      const k=verts.length/3;
      verts.push(x+nx,y+ny,za,x-nx,y-ny,za,xx-nx,yy-ny,zb,xx+nx,yy+ny,zb,
                 x+nx,y+ny,za-1.3,x-nx,y-ny,za-1.3,xx-nx,yy-ny,zb-1.3,xx+nx,yy+ny,zb-1.3);
      inds.push(k,k+1,k+2,k,k+2,k+3,k,k+3,k+7,k,k+7,k+4,k+2,k+1,k+5,k+2,k+5,k+6);
    }
  }
  const g=new THREE.BufferGeometry();
  g.setAttribute('position',new THREE.Float32BufferAttribute(verts,3));g.setIndex(inds);g.computeVertexNormals();
  return g;
}

// Original overview meshes; entity widths, lengths and heights are approximate
// display dimensions in metres. The simulation controls position and timing.
export function sharedScene(getActors,getVisibility,getStructures){
  let renderer,scene,camera,city,rail,railStamp='',removed=false;
  const loader=new GLTFLoader(),fleet=new Map(),assets={landmarks:'idle',fleet:'idle'};
  const fromYUp=new THREE.Matrix4().makeRotationX(Math.PI/2);
  function load(name,map,accept){
    if(assets[name]!=='idle')return;
    assets[name]='loading';
    loader.load(sitePath('/city/'+name+'.glb'),gltf=>{
      if(removed){release(gltf.scene);return;}
      accept(gltf.scene);assets[name]='ready';map.triggerRepaint();
    },undefined,()=>{assets[name]='unavailable';});
  }
  const base=new THREE.Matrix4(),transform=new THREE.Object3D();
  const up=new THREE.Vector3(0,0,1);
  const tint=new THREE.Color();
  return {
    id:'city-objects',type:'custom',renderingMode:'3d',assets,
    onAdd(map,gl){
      this.map=map;scene=new THREE.Scene();camera=new THREE.Camera();
      renderer=new THREE.WebGLRenderer({canvas:map.getCanvas(),context:gl,antialias:true});
      renderer.autoClear=false;
      scene.add(new THREE.AmbientLight(0xffffff,1.75));
      const light=new THREE.DirectionalLight(0xfff4da,2.3);light.position.set(-.55,.75,1).normalize();scene.add(light);
      city=new THREE.Group();scene.add(city);
      rail=new THREE.Mesh(new THREE.BufferGeometry(),new THREE.MeshLambertMaterial({color:'#abb1ab',side:THREE.DoubleSide}));rail.frustumCulled=false;scene.add(rail);
    },
    render(gl,args){
      const zoom=this.map.getZoom(),visibility=getVisibility();
      const close=zoom>=14.8 && visibility.vehicles;
      const major=zoom>=10.4 && visibility.buildings && towerPoints.some(p=>this.map.getBounds().contains(p));
      const drawRail=zoom>=13.7 && visibility.rail;
      if(!close && !major && !drawRail)return;
      if(major)load('landmarks',this.map,root=>{
        // glTF is Y-up; scene/map local space is Z-up in metres.
        root.rotation.x=Math.PI/2;city.add(root);
      });
      if(close)load('fleet',this.map,root=>{
        for(const obj of root.children){
          const geometry=obj.geometry.clone().applyMatrix4(fromYUp);
          const material=new THREE.MeshLambertMaterial({vertexColors:true});
          const instance=new THREE.InstancedMesh(geometry,material,384);
          instance.count=0;instance.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
          instance.frustumCulled=false;fleet.set(obj.userData.profile||obj.name,instance);scene.add(instance);
          if(obj.userData.profile==='train'){
            const mat=material.clone();mat.depthTest=false;mat.depthWrite=false;
            const cutaway=new THREE.InstancedMesh(geometry,mat,64);
            cutaway.count=0;cutaway.frustumCulled=false;cutaway.renderOrder=80;
            cutaway.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
            fleet.set('underground',cutaway);scene.add(cutaway);
          }
        }
        release(root);
      });
      // Rebase the float32 GPU instance transforms to the current 0.05° cell.
      // The projected origin itself stays in float64 through the matrix product.
      const center=this.map.getCenter();
      const ref=mc([Math.round(center.lng*20)/20,Math.round(center.lat*20)/20]);
      const scale=ref.meterInMercatorCoordinateUnits();
      base.makeTranslation(ref.x,ref.y,0).multiply(new THREE.Matrix4().makeScale(scale,-scale,scale));
      camera.projectionMatrix.fromArray(args.defaultProjectionData.mainMatrix).multiply(base);
      city.visible=major;
      if(major){
        const [x,y]=vector(landmarkOrigin,ref);city.position.set(x,y,0);
        const heights=towerPoints.map(p=>this.map.queryTerrainElevation(p)||0);
        for(const obj of city.children[0]?.children||[])obj.position.y=heights[obj.userData.tower]||0;
      }
      rail.visible=drawRail;
      if(drawRail){
        const key=[ref.x,ref.y,Math.round(center.lng*280),Math.round(center.lat*280),Math.floor(zoom),Math.round(this.map.getBearing()/15),getStructures().features.length].join('/');
        if(key!==railStamp){
          rail.geometry.dispose();rail.geometry=guideway(getStructures(),this.map,ref);railStamp=key;
        }
      }
      for(const instance of fleet.values())instance.count=0;
      if(close)for(const a of getActors()){
        const instance=fleet.get(a.structure==='tunnel'&&visibility.underground?'underground':profiles[a.mode]||'saloon');
        if(!instance||instance.count>=instance.instanceMatrix.count)continue;
        const n=instance.count++,d=dims[a.mode]||dims.car;
        const [x,y]=vector(a.coordinates,ref);
        transform.position.set(x,y,d[2]*.5+(a.elevation||0)+(this.map.queryTerrainElevation(a.coordinates)||0));
        transform.quaternion.setFromAxisAngle(up,-a.heading);
        transform.scale.set(d[0],d[1],d[2]);transform.updateMatrix();
        instance.setMatrixAt(n,transform.matrix);
        instance.setColorAt(n,tint.set(palette[a.mode]||palette.car));
      }
      for(const instance of fleet.values()){
        instance.instanceMatrix.needsUpdate=true;
        if(instance.instanceColor)instance.instanceColor.needsUpdate=true;
      }
      renderer.resetState();renderer.render(scene,camera);renderer.resetState();
    },
    onRemove(){
      removed=true;release(scene);
      for(const instance of fleet.values())instance.dispose();
      renderer.dispose();
    }
  };
}
