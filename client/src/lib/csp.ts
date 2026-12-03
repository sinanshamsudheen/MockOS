// Frontend security headers (docs/SECURITY.md §6): CSP allowing self, Supabase and the API
// origin, blob: for audio worklets / GLB / Monaco workers, and frame-ancestors 'none'.

export type CspOrigins = { supabaseUrl: string; apiBaseUrl: string };

const origin = (url: string): string => new URL(url).origin;
const wsOrigin = (url: string): string => origin(url).replace(/^http/, "ws");

export function buildCsp({ supabaseUrl, apiBaseUrl }: CspOrigins): string {
  const supabase = origin(supabaseUrl);
  const api = origin(apiBaseUrl);
  const directives: Record<string, string[]> = {
    "default-src": ["'self'"],
    // RSC/vinext bootstrap and the inline flight data need inline scripts (no nonce support yet).
    "script-src": ["'self'", "'unsafe-inline'", "'wasm-unsafe-eval'"],
    "style-src": ["'self'", "'unsafe-inline'"],
    "img-src": ["'self'", "data:", "blob:"],
    "font-src": ["'self'", "data:"],
    "connect-src": ["'self'", supabase, wsOrigin(supabaseUrl), api, "blob:", "data:"],
    "media-src": ["'self'", "blob:", "mediastream:"],
    "worker-src": ["'self'", "blob:"],
    "frame-src": ["'none'"],
    "frame-ancestors": ["'none'"],
    "object-src": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'", supabase],
  };
  return Object.entries(directives)
    .map(([name, values]) => `${name} ${values.join(" ")}`)
    .join("; ");
}

export function securityHeaders(origins: CspOrigins): Record<string, string> {
  return {
    "Content-Security-Policy": buildCsp(origins),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), geolocation=(), microphone=(self)",
    "X-Frame-Options": "DENY",
  };
}
