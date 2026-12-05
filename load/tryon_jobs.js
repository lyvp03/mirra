// B9 load: photo try-on jobs (UC12), about 10 jobs a minute, against the FAKE provider only
// (TRYON_PROVIDER=fake on the ai service under test: a real provider bills every job). Each job
// is created with an Idempotency-Key, then read until it is COMPLETED or FAILED, which measures
// the queue (time spent PENDING) and the time to a result.
//
// Needs one verified Customer: CUSTOMER_TOKEN (an access token, valid 15 minutes, so keep
// DURATION shorter) or CUSTOMER_EMAIL + CUSTOMER_PASSWORD (signed in once in setup). setup()
// accepts the current photo terms for that account, then uses PHOTO_ID (a photo the account
// already saved) or uploads PHOTO_FILE (a full-body JPEG or PNG, path relative to this file).
// The daily image quota (setting tryon.daily_image_quota, 5) must cover the run: raise it on
// staging for the run (UC27) to at least RATE × minutes. Each job asks for a colour not used yet
// so that no answer comes from the result cache; past the pool the cached answers are counted
// apart (`tryon_cached`).
//
//   k6 run -e CUSTOMER_TOKEN=... -e PHOTO_FILE=me.jpg load/tryon_jobs.js
//
// Env: BASE_URL (or CORE_URL, AI_URL), RATE (10 per minute), DURATION (10m), POLL_SECONDS (2),
// JOB_TIMEOUT_SECONDS (300).
import { check, sleep } from 'k6';
import exec from 'k6/execution';
import http from 'k6/http';
import { Counter, Rate, Trend } from 'k6/metrics';

import { allProducts } from './lib/catalog.js';
import { AI_URL, CORE_URL, thresholds } from './lib/config.js';
import { get, json, post, signIn, uuid4 } from './lib/http.js';

const RATE = Number(__ENV.RATE || 10);
const POLL_SECONDS = Number(__ENV.POLL_SECONDS || 2);
const JOB_TIMEOUT_MS = Number(__ENV.JOB_TIMEOUT_SECONDS || 300) * 1000;
const PHOTO = __ENV.PHOTO_FILE ? open(__ENV.PHOTO_FILE, 'b') : null;

const created = new Counter('tryon_jobs_created');
const cached = new Counter('tryon_cached');
const failed = new Rate('tryon_failed');
const queueWait = new Trend('tryon_queue_wait', true);
const completion = new Trend('tryon_completion', true);

export const options = {
  scenarios: {
    tryon: __ENV.ITERATIONS
      ? { executor: 'shared-iterations', vus: 1, iterations: Number(__ENV.ITERATIONS), maxDuration: '10m' }
      : {
          executor: 'constant-arrival-rate',
          rate: RATE,
          timeUnit: '1m',
          duration: __ENV.DURATION || '10m',
          preAllocatedVUs: Math.max(5, RATE),
          maxVUs: Math.max(20, RATE * 5),
        },
  },
  thresholds: thresholds(
    { 'POST /tryon/jobs': 'write', 'GET /tryon/jobs/[id]': 'read' },
    { tryon_failed: ['rate<0.01'] },
  ),
  setupTimeout: '3m',
};

function auth(token) {
  return { Authorization: `Bearer ${token}` };
}

export function setup() {
  let token = __ENV.CUSTOMER_TOKEN;
  if (!token) {
    if (!__ENV.CUSTOMER_EMAIL || !__ENV.CUSTOMER_PASSWORD) {
      throw new Error('Set CUSTOMER_TOKEN, or CUSTOMER_EMAIL and CUSTOMER_PASSWORD');
    }
    token = signIn(CORE_URL, __ENV.CUSTOMER_EMAIL, __ENV.CUSTOMER_PASSWORD);
  }
  const headers = auth(token);

  const consent = get(`${AI_URL}/tryon/consent`, 'GET /tryon/consent', 'setup', headers);
  if (consent.status !== 200) throw new Error(`GET /tryon/consent: ${consent.status} ${consent.body}`);
  if (!consent.json('accepted')) {
    const version = consent.json('terms_version');
    const res = post(`${AI_URL}/tryon/consent`, { terms_version: version }, 'POST /tryon/consent', 'setup', headers);
    if (res.status !== 204) throw new Error(`POST /tryon/consent: ${res.status} ${res.body}`);
  }

  let photoId = __ENV.PHOTO_ID;
  if (!photoId) {
    if (!PHOTO) throw new Error('Set PHOTO_ID or PHOTO_FILE');
    const name = __ENV.PHOTO_FILE.split('/').pop();
    const type = /\.png$/i.test(name) ? 'image/png' : 'image/jpeg';
    const res = http.post(
      `${AI_URL}/tryon/photos`,
      { file: http.file(PHOTO, name, type) },
      { headers, tags: { name: 'POST /tryon/photos', kind: 'setup' }, timeout: '60s' },
    );
    if (res.status !== 201) throw new Error(`POST /tryon/photos: ${res.status} ${res.body}`);
    photoId = res.json('id');
  }

  const quota = get(`${AI_URL}/tryon/quota`, 'GET /tryon/quota', 'setup', headers);
  console.log(`quota: ${quota.body}`);

  // One variant per product and colour: a try-on renders a colour, the size does not matter.
  const variants = [];
  for (const product of allProducts(CORE_URL, 'try_on=true&in_stock=true')) {
    const seen = new Set();
    for (const variant of product.variants) {
      if (variant.in_stock && !seen.has(variant.color)) {
        seen.add(variant.color);
        variants.push(variant.id);
      }
    }
  }
  if (variants.length === 0) throw new Error('No product can be tried on');
  console.log(`${variants.length} colours to try on`);
  return { token, photoId, variants };
}

export default function (data) {
  const headers = auth(data.token);
  const n = exec.scenario.iterationInTest;
  const body = { kind: 'IMAGE', photo_id: data.photoId, variant_ids: [data.variants[n % data.variants.length]] };
  const started = Date.now();
  const res = post(`${AI_URL}/tryon/jobs`, body, 'POST /tryon/jobs', 'write', Object.assign({ 'Idempotency-Key': uuid4() }, headers));
  const ok = check(res, { 'job accepted (202) or cached (200)': (r) => r.status === 202 || r.status === 200 });
  if (!ok) {
    console.warn(`job ${n}: ${res.status} ${res.body}`);
    failed.add(true);
    return;
  }
  if (res.status === 200) {
    cached.add(1);
    return;
  }
  created.add(1);
  const id = res.json('id');

  let status = res.json('status');
  let leftQueue = status !== 'PENDING';
  if (leftQueue) queueWait.add(0);
  while (status !== 'COMPLETED' && status !== 'FAILED' && Date.now() - started < JOB_TIMEOUT_MS) {
    sleep(POLL_SECONDS);
    const job = get(`${AI_URL}/tryon/jobs/${id}`, 'GET /tryon/jobs/[id]', 'read', headers);
    const out = json(job);
    if (job.status !== 200 || out === null) continue;
    status = out.status;
    if (!leftQueue && status !== 'PENDING') {
      leftQueue = true;
      queueWait.add(Date.now() - started);
    }
  }
  const done = status === 'COMPLETED';
  failed.add(!done);
  check(status, { 'job completed': () => done });
  if (done) completion.add(Date.now() - started);
  else console.warn(`job ${id} ended ${status}`);
}
