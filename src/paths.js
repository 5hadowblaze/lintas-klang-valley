// Vite emits BASE_URL with a trailing slash for both root and project sites.
export function sitePath(path) {
  if (/^(?:[a-z][a-z0-9+.-]*:|\/\/|#)/i.test(path)) return path;
  const base = (import.meta.env?.BASE_URL || '/').replace(/\/$/, '');
  if (base && (path === base || path.startsWith(base + '/'))) return path;
  return base + '/' + path.replace(/^\/+/, '');
}
