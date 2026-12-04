// One worker keeps the model's existing bounded Python caches across scenario edits.
let worker;
let sequence = 0;
const pending = new Map();

function activeWorker() {
  if (worker) return worker;
  worker = new Worker(new URL('./pages-worker.js', import.meta.url), { type: 'module' });
  worker.onmessage = ({data}) => {
    const request = pending.get(data.id);
    if (!request) return;
    pending.delete(data.id);
    if (data.error) request.reject(new Error(data.error));
    else request.resolve(data.value);
  };
  worker.onerror = event => {
    const thrown = new Error(event.message || 'The browser model worker could not start.');
    for (const request of pending.values()) request.reject(thrown);
    pending.clear();
    worker.terminate();
    worker = null;
  };
  return worker;
}

export function callPagesModel(operation, payload = {}) {
  return new Promise((resolve, reject) => {
    const model = activeWorker();
    const id = ++sequence;
    const root = new URL(import.meta.env?.BASE_URL || './', document.baseURI);
    pending.set(id, {resolve, reject});
    model.postMessage({id, operation, payload, base: new URL('pages-model/', root).href});
  });
}
