// uiproject.kz Worker: orders, Kaspi payment confirmation, licence issue and gated downloads for UI-CAD Pro.
// Static pages are served by the assets binding; this script only answers /api/* and hides /_pro/*.
//
// PAYMENT_MODE: "off" (default, checkout closed), "test" (simulated Kaspi, TEST key), "live".
import { TEST_PRIVATE_JWK } from './test-key.js';
import PUBLIC_KEY from '../editions/public-key.json';

const PRO_ASSET = '/_pro/ui-cad-pro.dat';
const PENDING_DAYS = 7;
const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, account TEXT NOT NULL UNIQUE, token TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL, amount_kzt INTEGER NOT NULL, price_usd TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL, paid_at TEXT, kaspi_txn_id TEXT UNIQUE, kaspi_txn_date TEXT, renew_of TEXT, licence_id TEXT, licence TEXT, issued TEXT, expires TEXT, test INTEGER NOT NULL DEFAULT 0)`,
  `CREATE INDEX IF NOT EXISTS orders_licence ON orders(licence_id)`,
  `CREATE TABLE IF NOT EXISTS kaspi_txns (prv_txn INTEGER PRIMARY KEY AUTOINCREMENT, txn_id TEXT NOT NULL UNIQUE, account TEXT NOT NULL, sum TEXT NOT NULL, txn_date TEXT, response TEXT NOT NULL, repeats INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)`,
];
let schemaReady = null;
const ready = env => schemaReady || (schemaReady = env.DB.batch(SCHEMA.map(s => env.DB.prepare(s))).catch(e => { schemaReady = null; throw e; }));

const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });
const err = (status, message) => json({ error: message }, status);
const mode = env => (env.PAYMENT_MODE === 'live' || env.PAYMENT_MODE === 'test') ? env.PAYMENT_MODE : 'off';
const hex = n => [...crypto.getRandomValues(new Uint8Array(n))].map(b => b.toString(16).padStart(2, '0')).join('');
const b64u = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const iso = d => d.toISOString();
const day = d => d.toISOString().slice(0, 10);

function same(a, b) { // comparison that does not stop at the first different character
  a = String(a || ''); b = String(b || ''); let r = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) r |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return r === 0;
}
function addMonths(dateStr, months) { // same day of the month, clamped to the month's length
  const [y, m, d] = dateStr.split('-').map(Number), t = new Date(Date.UTC(y, m - 1 + months, 1));
  const last = new Date(Date.UTC(t.getUTCFullYear(), t.getUTCMonth() + 1, 0)).getUTCDate();
  t.setUTCDate(Math.min(d, last)); return day(t);
}
function price(env) {
  const kzt = parseInt(env.PRICE_KZT, 10);
  return { kzt: Number.isFinite(kzt) && kzt > 0 ? kzt : 0, usd: String(env.PRICE_USD || '10'), months: parseInt(env.LICENCE_MONTHS, 10) || 12 };
}
function signingKey(env) {
  const m = mode(env);
  if (m === 'test') return { jwk: TEST_PRIVATE_JWK, test: true };
  if (m === 'live') {
    if (PUBLIC_KEY.test) throw new Error('the Pro build still carries the TEST public key');
    if (!env.LICENCE_PRIVATE_JWK) throw new Error('LICENCE_PRIVATE_JWK is not set');
    return { jwk: JSON.parse(env.LICENCE_PRIVATE_JWK), test: false };
  }
  throw new Error('checkout is closed');
}
// what is missing before live payments can be taken; empty when everything is set
function liveProblems(env) {
  const p = [];
  if (PUBLIC_KEY.test) p.push('editions/public-key.json is the TEST key');
  if (!env.LICENCE_PRIVATE_JWK) p.push('secret LICENCE_PRIVATE_JWK');
  if (!env.KASPI_PATH_SECRET || String(env.KASPI_PATH_SECRET).length < 24) p.push('secret KASPI_PATH_SECRET (24 characters or more)');
  if (!price(env).kzt) p.push('variable PRICE_KZT');
  if (!env.KASPI_SERVICE_NAME) p.push('variable KASPI_SERVICE_NAME');
  return p;
}
function open(env) { const m = mode(env); return m === 'test' || (m === 'live' && liveProblems(env).length === 0); }

async function makeLicence(env, order, issued, expires) {
  const { jwk, test } = signingKey(env);
  const key = await crypto.subtle.importKey('jwk', jwk, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['sign']);
  const info = { v: 1, product: 'UI-CAD Pro', id: order.licence_id, name: order.name, email: order.email, issued, expires, order: order.account };
  if (test) info.test = true;
  const payload = b64u(new TextEncoder().encode(JSON.stringify(info)));
  const sig = b64u(await crypto.subtle.sign({ name: 'ECDSA', hash: 'SHA-256' }, key, new TextEncoder().encode(payload)));
  return JSON.stringify({ format: 'UI-CAD-LICENCE-1', info, payload, sig }, null, 2) + '\n';
}

function publicOrder(o, env) {
  const p = price(env), pending = o.status === 'pending';
  const tpl = env.KASPI_PAY_URL || '';
  return {
    id: o.id, number: o.account, status: effectiveStatus(o), name: o.name, email: o.email,
    amount_kzt: o.amount_kzt, price_usd: o.price_usd, months: p.months,
    created_at: o.created_at, paid_at: o.paid_at, renew_of: o.renew_of,
    licence_id: o.status === 'paid' ? o.licence_id : null, issued: o.issued, expires: o.expires,
    kaspi_txn_id: o.kaspi_txn_id, test: !!o.test, mode: mode(env),
    pay: pending ? { service: env.KASPI_SERVICE_NAME || '', url: tpl ? tpl.replaceAll('{order}', o.account).replaceAll('{amount}', String(o.amount_kzt)) : '' } : null,
    seller: { name: env.SELLER_NAME || '', bin: env.SELLER_BIN || '', address: env.SELLER_ADDRESS || '', email: env.SELLER_EMAIL || '' },
  };
}
function effectiveStatus(o) {
  if (o.status === 'pending' && Date.now() - Date.parse(o.created_at) > PENDING_DAYS * 864e5) return 'cancelled';
  return o.status;
}

// ---------- orders ----------
async function createOrder(req, env) {
  if (!open(env)) return err(503, 'Checkout is not open yet.');
  let b; try { b = await req.json(); } catch (e) { return err(400, 'The request could not be read.'); }
  const name = String(b.name || '').replace(/\s+/g, ' ').trim(), email = String(b.email || '').trim().toLowerCase();
  const renew = String(b.renew || '').trim().toUpperCase();
  if (name.length < 2 || name.length > 80) return err(400, 'Enter the name of the person who will use UI-CAD Pro (2 to 80 characters).');
  if (email.length > 120 || !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) return err(400, 'Enter a valid email address.');
  let renewOf = null;
  if (renew) {
    if (!/^UC-[A-Z0-9]{10}$/.test(renew)) return err(400, 'The licence number looks wrong. It is shown in UI-CAD Pro, for example UC-7K2M9QX4TB. Leave the field empty for a new licence.');
    const old = await env.DB.prepare(`SELECT licence_id FROM orders WHERE licence_id=?1 AND status='paid'`).bind(renew).first();
    if (!old) return err(400, 'No licence with this number was found. Leave the field empty to buy a new licence.');
    renewOf = renew;
  }
  const p = price(env), now = new Date();
  for (let i = 0; i < 6; i++) {
    const o = { id: crypto.randomUUID(), account: String(10000000 + (crypto.getRandomValues(new Uint32Array(1))[0] % 90000000)), token: hex(16) };
    try {
      await env.DB.prepare(`INSERT INTO orders (id,account,token,name,email,amount_kzt,price_usd,status,created_at,renew_of,test) VALUES (?1,?2,?3,?4,?5,?6,?7,'pending',?8,?9,?10)`)
        .bind(o.id, o.account, o.token, name, email, p.kzt, p.usd, iso(now), renewOf, mode(env) === 'test' ? 1 : 0).run();
      return json({ id: o.id, token: o.token, number: o.account }, 201);
    } catch (e) { if (!/UNIQUE/i.test(String(e && e.message))) throw e; }
  }
  return err(500, 'The order could not be created. Please try again.');
}
async function orderFor(env, id, token) {
  if (!/^[0-9a-f-]{36}$/.test(id || '')) return null;
  const o = await env.DB.prepare(`SELECT * FROM orders WHERE id=?1`).bind(id).first();
  return o && same(o.token, token) ? o : null;
}

// ---------- Kaspi "check" and "pay" (Kaspi.kz provider protocol, JSON answers) ----------
const money = n => (Math.round(n * 100) / 100).toFixed(2);
// Kaspi wants the sum as a number with two decimals, which JSON.stringify would shorten
function kaspiBody(o) {
  const sum = o.sum; const c = Object.assign({}, o); if (sum !== undefined) c.sum = '@@SUM@@';
  return JSON.stringify(c).replace('"@@SUM@@"', sum);
}
const kaspiResponse = body => new Response(body, { headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' } });

async function kaspiCore(env, q) {
  const command = q.command, txn = /^\d{1,18}$/.test(q.txn_id || '') ? q.txn_id : '';
  const bad = comment => kaspiBody({ txn_id: txn || String(q.txn_id || ''), result: 5, comment });
  if (!txn) return bad('Неверный txn_id');
  if (command !== 'check' && command !== 'pay') return bad('Неизвестная команда');
  const account = String(q.account || '');

  if (command === 'pay') { // the same confirmation again: give the answer that was given the first time
    const seen = await env.DB.prepare(`SELECT response FROM kaspi_txns WHERE txn_id=?1`).bind(txn).first();
    if (seen) { await env.DB.prepare(`UPDATE kaspi_txns SET repeats=repeats+1 WHERE txn_id=?1`).bind(txn).run(); return seen.response; }
  }
  if (!/^\d{8}$/.test(account)) return kaspiBody({ txn_id: txn, result: 1, comment: 'Заказ не найден' });
  const o = await env.DB.prepare(`SELECT * FROM orders WHERE account=?1`).bind(account).first();
  if (!o) return kaspiBody({ txn_id: txn, result: 1, comment: 'Заказ не найден' });
  const st = effectiveStatus(o);
  if (st === 'cancelled') return kaspiBody({ txn_id: txn, result: 2, comment: 'Заказ отменён' });
  if (st === 'paid') return kaspiBody({ txn_id: txn, result: 3, comment: 'Заказ уже оплачен' });

  if (command === 'check') {
    return kaspiBody({ txn_id: txn, result: 0, sum: money(o.amount_kzt), comment: '',
      fields: { field1: { '@name': 'Заказ', '#text': 'UI-CAD Pro, лицензия на ' + price(env).months + ' мес.' }, field2: { '@name': 'Покупатель', '#text': o.name } } });
  }
  // pay
  if (!/^\d{1,12}(\.\d{1,2})?$/.test(q.sum || '') || Math.round(parseFloat(q.sum) * 100) !== o.amount_kzt * 100)
    return kaspiBody({ txn_id: txn, result: 5, comment: 'Сумма не совпадает с суммой заказа ' + money(o.amount_kzt) });
  const txnDate = /^\d{14}$/.test(q.txn_date || '') ? q.txn_date : null;

  const now = new Date(), today = day(now), months = price(env).months;
  let base = today;
  if (o.renew_of) { // a renewal bought early continues from the end of the current licence
    const old = await env.DB.prepare(`SELECT MAX(expires) AS e FROM orders WHERE status='paid' AND (licence_id=?1 OR renew_of=?1)`).bind(o.renew_of).first();
    if (old && old.e && old.e > today) base = old.e;
  }
  o.licence_id = 'UC-' + [...crypto.getRandomValues(new Uint8Array(10))].map(b => '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'[b % 32]).join('');
  const expires = addMonths(base, months);
  let licence;
  try { licence = await makeLicence(env, o, today, expires); }
  catch (e) { return kaspiBody({ txn_id: txn, result: 5, comment: 'Лицензия не может быть выпущена' }); }

  try {
    const ins = await env.DB.prepare(`INSERT INTO kaspi_txns (txn_id,account,sum,txn_date,response,created_at) VALUES (?1,?2,?3,?4,'',?5)`).bind(txn, account, money(o.amount_kzt), txnDate, iso(now)).run();
    const prv = ins.meta.last_row_id;
    const upd = await env.DB.prepare(`UPDATE orders SET status='paid', paid_at=?2, kaspi_txn_id=?3, kaspi_txn_date=?4, licence_id=?5, licence=?6, issued=?7, expires=?8 WHERE id=?1 AND status='pending'`)
      .bind(o.id, iso(now), txn, txnDate, o.licence_id, licence, today, expires).run();
    if (!upd.meta.changes) { // another confirmation paid this order a moment ago
      const body = kaspiBody({ txn_id: txn, result: 3, comment: 'Заказ уже оплачен' });
      await env.DB.prepare(`UPDATE kaspi_txns SET response=?2 WHERE txn_id=?1`).bind(txn, body).run(); return body;
    }
    const body = kaspiBody({ txn_id: txn, prv_txn_id: String(prv), result: 0, sum: money(o.amount_kzt), comment: 'OK' });
    await env.DB.prepare(`UPDATE kaspi_txns SET response=?2 WHERE txn_id=?1`).bind(txn, body).run();
    return body;
  } catch (e) {
    if (/UNIQUE/i.test(String(e && e.message))) { // the same txn_id arrived twice at the same moment
      for (let i = 0; i < 20; i++) {
        const seen = await env.DB.prepare(`SELECT response FROM kaspi_txns WHERE txn_id=?1`).bind(txn).first();
        if (seen && seen.response) return seen.response;
        await new Promise(r => setTimeout(r, 100));
      }
      return kaspiBody({ txn_id: txn, result: 4, comment: 'Платёж в обработке' });
    }
    throw e;
  }
}
async function kaspiEndpoint(req, env, url, secret) {
  const q = Object.fromEntries(url.searchParams), m = mode(env);
  const closed = () => kaspiResponse(kaspiBody({ txn_id: String(q.txn_id || ''), result: 5, comment: 'Приём оплат недоступен' }));
  if (req.method !== 'GET') return closed();
  if (m === 'live') {
    if (liveProblems(env).length || !same(secret, env.KASPI_PATH_SECRET)) return new Response('Not found', { status: 404 });
    const ips = String(env.KASPI_IPS || '194.187.247.152').split(',').map(s => s.trim()).filter(Boolean);
    if (!ips.includes(req.headers.get('cf-connecting-ip') || '')) return closed();
  } else if (m !== 'test' || secret !== 'test') return new Response('Not found', { status: 404 });
  await ready(env);
  return kaspiResponse(await kaspiCore(env, q));
}

// ---------- router ----------
export default {
  async fetch(req, env0) {
    const url = new URL(req.url), path = url.pathname;
    // a preview address listed in TEST_HOSTS always runs in test mode; the public site follows PAYMENT_MODE
    const env = Object.create(env0);
    if (String(env0.TEST_HOSTS || '').split(',').map(s => s.trim().toLowerCase()).filter(Boolean).includes(url.hostname.toLowerCase())) env.PAYMENT_MODE = 'test';
    if (path.startsWith('/_pro/')) return new Response('Not found', { status: 404 }); // the Pro file is only given out through an order
    if (!path.startsWith('/api/')) return env.ASSETS.fetch(req);
    try {
      if (path === '/api/config' && req.method === 'GET') {
        const p = price(env), m = mode(env);
        return json({ open: open(env), mode: m, price_usd: p.usd, price_kzt: p.kzt, months: p.months, service: env.KASPI_SERVICE_NAME || '',
          seller: { name: env.SELLER_NAME || '', bin: env.SELLER_BIN || '', address: env.SELLER_ADDRESS || '', email: env.SELLER_EMAIL || '' } });
      }
      let m;
      if ((m = path.match(/^\/api\/kaspi\/([^/]+)$/))) return kaspiEndpoint(req, env, url, m[1]);
      if (mode(env) === 'off') return err(503, 'Checkout is not open yet.');
      await ready(env);

      if (path === '/api/orders' && req.method === 'POST') return createOrder(req, env);

      if ((m = path.match(/^\/api\/orders\/([^/]+)(?:\/(licence|app|cancel))?$/))) {
        const o = await orderFor(env, m[1], url.searchParams.get('t'));
        if (!o) return err(404, 'Order not found. Check that the link is complete.');
        const st = effectiveStatus(o);
        if (!m[2] && req.method === 'GET') return json(publicOrder(o, env));
        if (m[2] === 'cancel' && req.method === 'POST') {
          if (st === 'paid') return err(409, 'This order is already paid and cannot be cancelled here.');
          await env.DB.prepare(`UPDATE orders SET status='cancelled' WHERE id=?1 AND status='pending'`).bind(o.id).run();
          return json(publicOrder(await orderFor(env, o.id, o.token), env));
        }
        if ((m[2] === 'licence' || m[2] === 'app') && req.method === 'GET') {
          if (st !== 'paid') return err(402, 'This order is not paid yet.');
          if (m[2] === 'licence') return new Response(o.licence, { headers: { 'content-type': 'application/octet-stream', 'content-disposition': 'attachment; filename="UI-CAD-Pro-' + o.licence_id + '.lic"', 'cache-control': 'no-store' } });
          const a = await env.ASSETS.fetch(new Request(new URL(PRO_ASSET, url)));
          if (!a.ok) return err(500, 'The application file is missing on the server.');
          return new Response(a.body, { headers: { 'content-type': 'text/html; charset=utf-8', 'content-disposition': 'attachment; filename="UI-CAD-Pro.html"', 'cache-control': 'no-store' } });
        }
        return err(405, 'Method not allowed.');
      }

      // test mode only: play Kaspi's part (check, then pay) for an order
      if (path === '/api/test/pay' && req.method === 'POST') {
        if (mode(env) !== 'test') return err(404, 'Not found.');
        const b = await req.json(), o = await orderFor(env, b.id, b.t);
        if (!o) return err(404, 'Order not found.');
        const txn = b.txn_id || String(Date.now()) + String(Math.floor(Math.random() * 900) + 100);
        const check = JSON.parse(await kaspiCore(env, { command: 'check', txn_id: String(BigInt(txn) - 1n), account: o.account, sum: '0.00' }));
        const d = new Date(), stamp = d.toISOString().replace(/\D/g, '').slice(0, 14);
        const pay = JSON.parse(await kaspiCore(env, { command: 'pay', txn_id: txn, account: o.account, sum: b.sum || money(o.amount_kzt), txn_date: stamp }));
        return json({ txn_id: txn, check, pay });
      }
      return err(404, 'Not found.');
    } catch (e) {
      console.error('api error', path, e && e.stack || e);
      return err(500, 'The server could not complete the request. Please try again in a minute.');
    }
  },
};
