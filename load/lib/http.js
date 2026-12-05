// Request helpers: every request carries a `name` (the endpoint, for per-endpoint p95) and a
// `kind` (read, write, page or setup) tag. Setup requests are tagged `setup` so that preparing a
// run never counts towards the read and write thresholds.
import http from 'k6/http';
import { randomBytes } from 'k6/crypto';

const TIMEOUT = __ENV.HTTP_TIMEOUT || '30s';

function params(name, kind, headers) {
  return {
    headers: Object.assign({ Accept: 'application/json' }, headers || {}),
    tags: { name, kind },
    timeout: TIMEOUT,
  };
}

export function get(url, name, kind = 'read', headers = undefined) {
  return http.get(url, params(name, kind, headers));
}

export function post(url, body, name, kind = 'write', headers = undefined) {
  const p = params(name, kind, Object.assign({ 'Content-Type': 'application/json' }, headers || {}));
  return http.post(url, body === null ? null : JSON.stringify(body), p);
}

/** The parsed JSON body, or null when the answer is not JSON. */
export function json(response) {
  try {
    return response.json();
  } catch (_) {
    return null;
  }
}

/** A random version 4 UUID, for Idempotency-Key headers. */
export function uuid4() {
  const b = new Uint8Array(randomBytes(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const hex = Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function pick(items) {
  return items[Math.floor(Math.random() * items.length)];
}

/** An access token from core's sign-in (B5 3-1); the refresh cookie is not needed here. */
export function signIn(coreUrl, email, password) {
  const res = post(`${coreUrl}/auth/login`, { email, password }, 'POST /auth/login', 'setup');
  if (res.status !== 200) {
    throw new Error(`sign-in of ${email} failed: ${res.status} ${res.body}`);
  }
  return res.json('access_token');
}
