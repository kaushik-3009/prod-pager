// Realistic baseline traffic: browse-heavy mix with logged-in purchases.
//   RATE      total iterations/s (default 20)
//   DURATION  e.g. 5m (default 2m)
//   BASE_URL  gateway (default http://localhost:8080)
//   USERS     distinct logged-in users (default 50)
import http from 'k6/http';
import { check } from 'k6';

const BASE = __ENV.BASE_URL || 'http://localhost:8080';
const RATE = parseInt(__ENV.RATE || '20', 10);
const USERS = parseInt(__ENV.USERS || '50', 10);

export const options = {
  scenarios: {
    shop: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: __ENV.DURATION || '2m',
      preAllocatedVUs: Math.max(10, RATE),
      maxVUs: RATE * 5,
    },
  },
  summaryTrendStats: ['avg', 'p(50)', 'p(90)', 'p(99)', 'max'],
  thresholds: {
    // Reported, not enforced: faults are supposed to break these.
    http_req_failed: [{ threshold: 'rate<1', abortOnFail: false }],
  },
};

export function setup() {
  const tokens = [];
  for (let i = 1; i <= USERS; i++) {
    const r = http.post(`${BASE}/api/login`,
      JSON.stringify({ email: `user${i}@example.test`, password: 'password' }),
      { headers: { 'Content-Type': 'application/json' }, tags: { name: 'login' } });
    if (r.status === 200) tokens.push(r.json('token'));
  }
  if (tokens.length === 0) throw new Error('no user could log in; is the stack up?');
  return { tokens };
}

export default function (data) {
  const tok = data.tokens[Math.floor(Math.random() * data.tokens.length)];
  const auth = { headers: { Authorization: `Bearer ${tok}`, 'Content-Type': 'application/json' } };
  const p = Math.random();
  if (p < 0.6) {
    const r = http.get(`${BASE}/api/products`, { tags: { name: 'products' } });
    check(r, { 'products 200': (x) => x.status === 200 });
  } else if (p < 0.85) {
    const body = JSON.stringify({ product_id: 1 + Math.floor(Math.random() * 200), qty: 1 + Math.floor(Math.random() * 2) });
    const r = http.post(`${BASE}/api/orders`, body, Object.assign({ tags: { name: 'place_order' } }, auth));
    check(r, { 'order 201': (x) => x.status === 201 });
  } else {
    const r = http.get(`${BASE}/api/orders`, Object.assign({ tags: { name: 'list_orders' } }, auth));
    check(r, { 'orders 200': (x) => x.status === 200 });
  }
}
