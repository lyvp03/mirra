// Where the scenarios send their requests, and the B9 thresholds they are judged by.
//
// On staging everything sits behind Caddy on one origin (B5 1-1): BASE_URL=https://staging.example
// is enough. Locally the services listen on their own ports, so each one can be pointed at
// separately (CORE_URL, AI_URL, WEB_URL).

const trim = (url) => url.replace(/\/+$/, '');

export const BASE_URL = trim(__ENV.BASE_URL || 'http://127.0.0.1:8080');
export const CORE_URL = trim(__ENV.CORE_URL || `${BASE_URL}/api/v1`);
export const AI_URL = trim(__ENV.AI_URL || `${BASE_URL}/ai/v1`);
export const WEB_URL = trim(__ENV.WEB_URL || BASE_URL);

// B9 "Kiểm thử phi chức năng": reads p95 < 500 ms, writes p95 < 1 s, error rate < 1 %.
export const READ_P95_MS = Number(__ENV.READ_P95_MS || 500);
export const WRITE_P95_MS = Number(__ENV.WRITE_P95_MS || 1000);
export const ERROR_RATE = Number(__ENV.ERROR_RATE || 0.01);
// Server-rendered pages of the web are not in the NFR table; this bound is an assumption of the
// load plan, reported beside the API figures (override with PAGE_P95_MS).
export const PAGE_P95_MS = Number(__ENV.PAGE_P95_MS || 1000);

export const THINK_SECONDS = Number(__ENV.THINK_SECONDS || 1);

/**
 * The scenario's load: the B9 shape by default, or a short constant run when VUS (and DURATION)
 * are given, or a fixed number of iterations when ITERATIONS is given (a dry run).
 */
export function scenario(name, standard) {
  if (__ENV.ITERATIONS) {
    return {
      [name]: {
        executor: 'shared-iterations',
        vus: Number(__ENV.VUS || 1),
        iterations: Number(__ENV.ITERATIONS),
        maxDuration: __ENV.DURATION || '5m',
      },
    };
  }
  if (__ENV.VUS) {
    return {
      [name]: {
        executor: 'constant-vus',
        vus: Number(__ENV.VUS),
        duration: __ENV.DURATION || '30s',
      },
    };
  }
  return { [name]: standard };
}

/** The ramp to `target` VUs of B9: up, hold, down. HOLD changes the plateau. */
export function ramp(target) {
  return {
    executor: 'ramping-vus',
    startVUs: 0,
    stages: [
      { duration: __ENV.RAMP || '1m', target },
      { duration: __ENV.HOLD || '3m', target },
      { duration: '30s', target: 0 },
    ],
    gracefulRampDown: '30s',
  };
}

/**
 * Thresholds: the error rate, the checks, and p95 per kind of request (read, write, page) and per
 * endpoint, so the end-of-test summary lists the p95 of every endpoint against its bound.
 * `endpoints` maps a request name (the `name` tag) to its kind.
 */
export function thresholds(endpoints, extra = {}) {
  const bound = { read: READ_P95_MS, write: WRITE_P95_MS, page: PAGE_P95_MS };
  const result = {
    http_req_failed: [`rate<${ERROR_RATE}`],
    checks: [`rate>${1 - ERROR_RATE}`],
  };
  const kinds = new Set(Object.values(endpoints));
  for (const kind of kinds) {
    result[`http_req_duration{kind:${kind}}`] = [`p(95)<${bound[kind]}`];
  }
  for (const [name, kind] of Object.entries(endpoints)) {
    result[`http_req_duration{kind:${kind},name:${name}}`] = [`p(95)<${bound[kind]}`];
  }
  return Object.assign(result, extra);
}
