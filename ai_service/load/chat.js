// k6 chat scenario (B9: about 10 VUs over SSE). Guests chat; every turn calls the real chat model,
// so a run costs money. See ai_service/README.md.
//
// k6 reads a response to its end, so it measures the whole turn and the first byte, not the first
// token. The first-token time (NFR03) comes from the agent evaluation and from Langfuse.
//
// The service under test needs RATE_LIMIT_PER_MINUTE=0 (all users share one address) and
// CHAT_GUEST_SESSIONS_PER_IP_HOUR at least as high as VUS.
import { check, sleep } from 'k6';
import http from 'k6/http';
import { Trend } from 'k6/metrics';

const BASE = `${__ENV.BASE_URL || 'http://127.0.0.1:8001'}/ai/v1/chat`;
const VUS = Number(__ENV.VUS || 10);
const ITERATIONS = Number(__ENV.ITERATIONS || 0); // set for a short check instead of DURATION
const THINK_SECONDS = Number(__ENV.THINK_SECONDS || 5);

const QUESTIONS = [
  'Tìm giúp mình đầm dự tiệc khoảng 1 triệu',
  'Shop đổi trả trong bao lâu?',
  'Có áo sơ mi màu trắng không?',
  'Mình cao 1m60 nặng 50kg thì mặc size gì?',
  'Gợi ý chân váy mặc đi làm',
];

const turn = new Trend('chat_turn_duration', true);
const firstByte = new Trend('chat_first_byte', true);

export const options = {
  scenarios: {
    chat: ITERATIONS
      ? { executor: 'shared-iterations', vus: VUS, iterations: ITERATIONS, maxDuration: '5m' }
      : { executor: 'constant-vus', vus: VUS, duration: __ENV.DURATION || '2m' },
  },
  thresholds: {
    checks: ['rate>0.99'],
    http_req_failed: ['rate<0.01'], // B9: error rate under 1 %
    chat_turn_duration: ['p(95)<15000'],
  },
};

let session; // one guest session per virtual user
let sent = 0;

function post(url, body, headers) {
  return http.post(url, body === null ? null : JSON.stringify(body), {
    headers: Object.assign({ 'Content-Type': 'application/json' }, headers),
    timeout: '60s',
  });
}

export default function () {
  // A guest session allows 20 messages (chat.guest_session_limit).
  if (!session || sent >= 20) {
    const created = post(`${BASE}/guest-sessions`, null, {});
    if (!check(created, { 'guest session created': (r) => r.status === 201 })) {
      sleep(THINK_SECONDS);
      return;
    }
    session = created.json('guest_session_id');
    sent = 0;
  }
  const headers = { 'X-Guest-Session': session };
  const conversation = post(`${BASE}/conversations`, {}, headers);
  if (!check(conversation, { 'conversation created': (r) => r.status === 201 })) {
    sleep(THINK_SECONDS);
    return;
  }
  const content = QUESTIONS[Math.floor(Math.random() * QUESTIONS.length)];
  const url = `${BASE}/conversations/${conversation.json('id')}/messages`;
  const answer = post(url, { content }, headers);
  sent += 1;
  check(answer, {
    'turn answered': (r) => r.status === 200,
    'stream finished': (r) => String(r.body).includes('event: message.end'),
    'no error event': (r) => !String(r.body).includes('event: error'),
  });
  turn.add(answer.timings.duration);
  firstByte.add(answer.timings.waiting);
  sleep(THINK_SECONDS);
}
