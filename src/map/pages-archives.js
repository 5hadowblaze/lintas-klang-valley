import {PMTiles} from 'pmtiles';
import {sitePath} from '../paths.js';

const cache=new Map();
let registered;
const maxChunks=64; // 16 MiB of completed range data, shared by both panes.
function chunk(url){
  const existing=cache.get(url);
  if(existing){cache.delete(url);cache.set(url,existing);return existing;}
  const result=fetch(url).then(r=>{
    if(!r.ok)throw Error('Map archive part unavailable: '+r.status);
    return r.arrayBuffer();
  }).catch(e=>{if(cache.get(url)===result)cache.delete(url);throw e;});
  cache.set(url,result);
  if(cache.size>maxChunks)cache.delete(cache.keys().next().value);
  return result;
}
class StaticArchive {
  constructor(name,meta){
    this.key=new URL(sitePath('/city/'+name+'.pmtiles'),location.href).href;
    this.meta=meta;
  }
  getKey(){return this.key;}
  async getBytes(offset,length,signal){
    if(signal?.aborted)throw new DOMException('Tile request cancelled','AbortError');
    const {bytes,size,directory}=this.meta,end=Math.min(bytes,offset+length);
    if(offset<0||end<=offset)throw Error('Invalid map archive range');
    const first=Math.floor(offset/size),last=Math.floor((end-1)/size),requests=[];
    for(let n=first;n<=last;n++)requests.push(chunk(sitePath('/city/'+directory+'/'+n+'.part')));
    const parts=await Promise.all(requests);
    if(signal?.aborted)throw new DOMException('Tile request cancelled','AbortError');
    if(parts.length===1)return {data:parts[0].slice(offset-first*size,end-first*size)};
    const out=new Uint8Array(end-offset);
    for(let n=first;n<=last;n++){
      const start=Math.max(offset,n*size),stop=Math.min(end,(n+1)*size);
      out.set(new Uint8Array(parts[n-first],start-n*size,stop-start),start-offset);
    }
    return {data:out.buffer};
  }
}
export function registerPagesArchives(protocol){
  registered??=fetch(sitePath('/city/pages-archives.json')).then(async r=>{
    if(!r.ok)throw Error('Prepared map archives unavailable');
    const index=await r.json();
    for(const [name,meta] of Object.entries(index.archives))protocol.add(new PMTiles(new StaticArchive(name,meta)));
  }).catch(err=>{registered=null;throw err;});
  return registered;
}
