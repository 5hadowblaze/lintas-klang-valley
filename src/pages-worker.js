// All URLs come from the Pages deployment. Only the first model operation loads Python.
let ready;
let queued=Promise.resolve();

async function checkedFetch(url) {
  const response=await fetch(url);
  if(!response.ok)throw new Error('Could not load '+new URL(url).pathname+' ('+response.status+').');
  return response;
}
async function sha256(buffer) {
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',buffer)),x=>x.toString(16).padStart(2,'0')).join('');
}
async function boot(base) {
  const manifest=await (await checkedFetch(new URL('manifest.json',base))).json();
  const runtimeURL=new URL('runtime/',base).href;
  const loaderURL=new URL('pyodide.mjs',runtimeURL).href;
  const [{loadPyodide},archive]=await Promise.all([
    import(/* @vite-ignore */ loaderURL),
    checkedFetch(new URL(manifest.model,base)).then(r=>r.arrayBuffer()),
  ]);
  if(await sha256(archive)!==manifest.modelSha256)throw new Error('The browser model checksum does not match its manifest. Reload the page.');
  const py=await loadPyodide({indexURL:runtimeURL});
  py.FS.mkdirTree('/workspace');
  py.unpackArchive(archive,'zip',{extractDir:'/workspace'});
  py.runPython("import sys; sys.path.insert(0, '/workspace'); from scripts.pages_model import dispatch_json");
  return py.globals.get('dispatch_json');
}

async function importPayload(payload,base) {
  const source=payload.file || payload.bytes || payload.buffer;
  const buffer=source instanceof Blob ? await source.arrayBuffer() :
    ArrayBuffer.isView(source) ? source.buffer.slice(source.byteOffset,source.byteOffset+source.byteLength) :
    source instanceof ArrayBuffer ? source : new TextEncoder().encode(payload.text || '').buffer;
  const filename=payload.filename || source?.name || 'input.csv';
  const originalSha256=await sha256(buffer);
  const common={kind:payload.kind,filename,originalSha256};
  if(new TextDecoder().decode(buffer.slice(0,4))!=='PAR1' && !/\.parquet$/i.test(filename)){
    return {...common,text:new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(buffer)};
  }
  const parquetURL=new URL('parquet/reader.mjs',base).href;
  const {readTable}=await import(/* @vite-ignore */ parquetURL);
  const {columns,rows}=await readTable(buffer);
  return {...common,parquetColumns:columns,parquetRows:rows.map(row=>Object.fromEntries(
    Object.entries(row).map(([key,value])=>[key,value instanceof Date?value.toISOString().slice(0,10):typeof value==='bigint'?value.toString():value])))};
}

async function handle({id,operation,payload,base}) {
  try {
    ready ||= boot(base).catch(error=>{ready=null;throw error});
    const dispatch=await ready;
    const args=operation==='import'?await importPayload(payload,base):payload;
    const reply=dispatch(operation,JSON.stringify(args));
    if(typeof reply==='string'){
      const result=JSON.parse(reply);
      if(result.error)throw new Error(result.error);
      self.postMessage({id,value:result.value});
    }else{
      try{
        const bytes=reply instanceof Uint8Array?reply:reply.toJs();
        const output=bytes.slice().buffer;
        self.postMessage({id,value:output},[output]);
      }finally{reply.destroy?.()}
    }
  }catch(error){self.postMessage({id,error:error.message || String(error)})}
}
self.onmessage=({data})=>{queued=queued.then(()=>handle(data))};
