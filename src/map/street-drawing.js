import {sitePath} from '../paths.js';
let worker,sequence=0;
const requests=new Map();
function workerRoute(points){
  if(!worker){
    worker=new Worker(new URL('./pages-streets.worker.js',import.meta.url),{type:'module'});
    worker.onmessage=({data})=>{
      const request=requests.get(data.id);if(!request)return;requests.delete(data.id);
      if(data.error)request.reject(Error(data.error));else request.resolve(data.geometry);
    };
    worker.onerror=()=>{
      for(const request of requests.values())request.reject(Error('Street routing worker interrupted. Retry the drawing.'));
      requests.clear();worker.terminate();worker=null;
    };
  }
  const id=++sequence;
  return new Promise((resolve,reject)=>{requests.set(id,{resolve,reject});worker.postMessage({id,points});});
}
export async function drawStreet(points){
  if(import.meta.env.VITE_PAGES==='true')return workerRoute(points);
  const r=await fetch(sitePath('/api/v1/drawing/street-route'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(points)});
  const result=await r.json();if(!r.ok)throw Error(result.detail||'Street matching failed');return result;
}
