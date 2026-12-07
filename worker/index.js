// uiproject.kz Worker: orders, Kaspi payment confirmation, licence issue and gated downloads for UI-CAD Pro.
// Static pages are served by the assets binding; this script only answers /api/* and hides /_pro/*.
//
// PAYMENT_MODE: "off" (default, checkout closed), "test" (simulated Kaspi, TEST key), "live".
import { TEST_PRIVATE_JWK } from './test-key.js';
import PUBLIC_KEY from '../editions/public-key.json';

const PRO_ASSET = '/_pro/ui-cad-pro.dat';
const PENDING_DAYS = 7;
const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, account TEXT NOT NULL UNIQUE, token TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL, amount_kzt INTEGER NOT NULL, price_usd TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL, paid_at TEXT, kaspi_txn_id TEXT UNIQUE, kaspi_txn_date TEXT, renew_of TEXT, licence_id TEXT, licence TEXT, issued TEXT, expires TEXT, test INTEGER NOT NULL DEFAULT 0, pay_method TEXT, pay_ref TEXT)`,
  `CREATE INDEX IF NOT EXISTS orders_licence ON orders(licence_id)`,
  `CREATE TABLE IF NOT EXISTS card_invoices (invoice TEXT PRIMARY KEY, order_id TEXT NOT NULL, secret_hash TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', epay_id TEXT, reference TEXT, bank_status TEXT, verified INTEGER NOT NULL DEFAULT 0, note TEXT, created_at TEXT NOT NULL, updated_at TEXT)`,
  `CREATE INDEX IF NOT EXISTS card_invoices_order ON card_invoices(order_id)`,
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
// Halyk Bank ePay. The test merchant below is published in Halyk's documentation (epayment.kz/docs).
const EPAY_TEST = { client: 'test', secret: 'yF587AV9Ms94qN2QShFzVR3vFnWkhjbAK3sG', terminal: '67e34d63-102f-4bd1-898e-370781d0074d',
  oauth: 'https://test-epay-oauth.epayment.kz/oauth2/token', api: 'https://test-epay-api.epayment.kz', js: 'https://test-epay.epayment.kz/payform/payment-api.js' };
const EPAY_LIVE = { oauth: 'https://epay-oauth.homebank.kz/oauth2/token', api: 'https://epay-api.homebank.kz', js: 'https://epay.homebank.kz/payform/payment-api.js' };
function epay(env) {
  const m = mode(env); let c = null;
  if (m === 'test' && env.EPAY_TEST !== 'off') c = Object.assign({}, EPAY_TEST);
  if (m === 'live' && env.EPAY_CLIENT_ID && env.EPAY_CLIENT_SECRET && env.EPAY_TERMINAL_ID) c = Object.assign({ client: env.EPAY_CLIENT_ID, secret: env.EPAY_CLIENT_SECRET, terminal: env.EPAY_TERMINAL_ID }, EPAY_LIVE);
  if (!c) return null;
  if (env.EPAY_OAUTH_URL) c.oauth = env.EPAY_OAUTH_URL; if (env.EPAY_API_URL) c.api = env.EPAY_API_URL; if (env.EPAY_JS_URL) c.js = env.EPAY_JS_URL;
  return c;
}
const kaspiReady = env => mode(env) === 'test' ? env.KASPI_TEST !== 'off' : mode(env) === 'live' && !!env.KASPI_SERVICE_NAME && String(env.KASPI_PATH_SECRET || '').length >= 24;
const methods = env => ({ kaspi: kaspiReady(env), card: !!epay(env) });
// what is missing before live payments can be taken; empty when everything is set
function liveProblems(env) {
  const p = [];
  if (PUBLIC_KEY.test) p.push('editions/public-key.json is the TEST key');
  if (!env.LICENCE_PRIVATE_JWK) p.push('secret LICENCE_PRIVATE_JWK');
  if (!price(env).kzt) p.push('variable PRICE_KZT');
  if (!kaspiReady(env) && !epay(env)) p.push('a payment method: Kaspi (KASPI_PATH_SECRET of 24 characters or more and KASPI_SERVICE_NAME) or Halyk ePay (EPAY_CLIENT_ID, EPAY_CLIENT_SECRET, EPAY_TERMINAL_ID)');
  return p;
}
function open(env) { const m = mode(env); return (m === 'test' || (m === 'live' && liveProblems(env).length === 0)) && (methods(env).kaspi || methods(env).card); }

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
    kaspi_txn_id: o.kaspi_txn_id, pay_method: o.pay_method || (o.kaspi_txn_id ? 'kaspi' : null), pay_ref: o.pay_ref || o.kaspi_txn_id, test: !!o.test, mode: mode(env), methods: methods(env),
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

// the licence for an order that has just been paid: number, dates and the signed file
async function issue(env, o) {
  const today = day(new Date()), months = price(env).months;
  let base = today;
  if (o.renew_of) { // a renewal bought early continues from the end of the current licence
    const old = await env.DB.prepare(`SELECT MAX(expires) AS e FROM orders WHERE status='paid' AND (licence_id=?1 OR renew_of=?1)`).bind(o.renew_of).first();
    if (old && old.e && old.e > today) base = old.e;
  }
  o.licence_id = 'UC-' + [...crypto.getRandomValues(new Uint8Array(10))].map(b => '23456789ABCDEFGHJKLMNPQRSTUVWXYZ'[b % 32]).join('');
  const expires = addMonths(base, months);
  return { id: o.licence_id, today, expires, text: await makeLicence(env, o, today, expires) };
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

  const now = new Date();
  let lic, licence, today, expires;
  try { lic = await issue(env, o); licence = lic.text; today = lic.today; expires = lic.expires; }
  catch (e) { return kaspiBody({ txn_id: txn, result: 5, comment: 'Лицензия не может быть выпущена' }); }

  try {
    const ins = await env.DB.prepare(`INSERT INTO kaspi_txns (txn_id,account,sum,txn_date,response,created_at) VALUES (?1,?2,?3,?4,'',?5)`).bind(txn, account, money(o.amount_kzt), txnDate, iso(now)).run();
    const prv = ins.meta.last_row_id;
    const upd = await env.DB.prepare(`UPDATE orders SET status='paid', paid_at=?2, kaspi_txn_id=?3, kaspi_txn_date=?4, licence_id=?5, licence=?6, issued=?7, expires=?8, pay_method='kaspi', pay_ref=?3 WHERE id=?1 AND status='pending'`)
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
    if (liveProblems(env).length || !kaspiReady(env) || !same(secret, env.KASPI_PATH_SECRET)) return new Response('Not found', { status: 404 });
    const ips = String(env.KASPI_IPS || '194.187.247.152').split(',').map(s => s.trim()).filter(Boolean);
    if (!ips.includes(req.headers.get('cf-connecting-ip') || '')) return closed();
  } else if (m !== 'test' || secret !== 'test' || !kaspiReady(env)) return new Response('Not found', { status: 404 });
  await ready(env);
  return kaspiResponse(await kaspiCore(env, q));
}

// ---------- bank card through Halyk ePay (payment page) ----------
async function epayToken(c, fields) {
  const body = new FormData();
  for (const [k, v] of Object.entries(Object.assign({ grant_type: 'client_credentials', client_id: c.client, client_secret: c.secret, terminal: c.terminal }, fields))) body.append(k, String(v));
  const r = await fetch(c.oauth, { method: 'POST', body });
  const j = await r.json().catch(() => null);
  if (!r.ok || !j || !j.access_token) throw new Error('ePay token: HTTP ' + r.status);
  return j;
}
// start a card payment: a new invoice number for every attempt, and the token the bank's payment page needs
async function cardStart(env, o, url) {
  const c = epay(env); if (!c) return err(503, 'Card payment is not available.');
  if (effectiveStatus(o) !== 'pending') return err(409, 'This order is not waiting for payment.');
  const n = (await env.DB.prepare(`SELECT COUNT(*) AS n FROM card_invoices WHERE order_id=?1`).bind(o.id).first()).n;
  if (n >= 30) return err(429, 'Too many card attempts for this order. Start a new order.');
  const invoice = o.account + String(n + 1).padStart(2, '0'), hash = hex(8).toUpperCase(), now = iso(new Date());
  const here = url.origin, back = here + '/cad/order/?id=' + encodeURIComponent(o.id) + '&t=' + encodeURIComponent(o.token);
  const post = here + '/api/epay/postlink';
  let token;
  try { token = await epayToken(c, { scope: 'payment', invoiceID: invoice, secret_hash: hash, amount: o.amount_kzt, currency: 'KZT', postLink: post, failurePostLink: post }); }
  catch (e) { console.error('epay token', e && e.message); return err(502, 'The bank\'s payment page could not be opened. Please try again in a minute. Nothing was charged.'); }
  await env.DB.prepare(`INSERT INTO card_invoices (invoice,order_id,secret_hash,status,created_at) VALUES (?1,?2,?3,'open',?4)`).bind(invoice, o.id, hash, now).run();
  return json({ lib: c.js, pay: { invoiceId: invoice, backLink: back + '&card=back', failureBackLink: back + '&card=failed', postLink: post, failurePostLink: post, language: 'ENG',
    description: 'UI-CAD Pro, licence for ' + price(env).months + ' months, order ' + o.account, accountId: o.account, terminal: c.terminal, amount: o.amount_kzt, currency: 'KZT', email: o.email, auth: token } });
}
// ask the bank what happened to an invoice. Returns null when the bank cannot be asked.
async function cardStatus(env, invoice) {
  const c = epay(env); if (!c) return null;
  try {
    const token = await epayToken(c, { scope: 'webapi usermanagement email_send verification statement statistics payment' });
    const r = await fetch(c.api.replace(/\/$/, '') + '/check-status/payment/transaction/' + encodeURIComponent(invoice), { headers: { authorization: 'Bearer ' + token.access_token } });
    const j = await r.json().catch(() => null);
    if (!j || !j.transaction) return j && String(j.resultCode) === '102' ? { found: false } : null;
    const tr = j.transaction;
    return { found: true, status: String(tr.statusName || '').toUpperCase(), amount: Number(tr.amount), currency: String(tr.currency || '').toUpperCase(), id: tr.id || '', reference: tr.reference || '' };
  } catch (e) { console.error('epay status', e && e.message); return null; }
}
// Bank statuses that mean the money was taken. AUTH is only a hold on the card: on a two-step terminal it is not money
// received until the seller charges it, so it counts only when EPAY_PAID_ON_AUTH is "on" (a one-step terminal that
// reports AUTH; ask Halyk which status the terminal ends in before switching it on).
const cardPaid = (env, status) => status === 'CHARGE' || (status === 'AUTH' && env.EPAY_PAID_ON_AUTH === 'on');
// In live mode a card payment is accepted only when the bank's own status check confirms it. The notification alone is
// not enough (it is believed on the invoice secret only); if the status cannot be read, the order waits and the order
// page asks again. EPAY_REQUIRE_STATUS: "on" forces this in test mode too, "off" lifts it (tests only).
const needStatus = env => env.EPAY_REQUIRE_STATUS === 'on' || (mode(env) === 'live' && env.EPAY_REQUIRE_STATUS !== 'off');
const CURRENCY = 'KZT';
// mark the order paid by card. The bank's own status decides when it can be read; otherwise the secret of the invoice does.
async function cardSettle(env, inv, claim) {
  const o = await env.DB.prepare(`SELECT * FROM orders WHERE id=?1`).bind(inv.order_id).first();
  if (!o) return 'no order';
  const now = iso(new Date()), st = await cardStatus(env, inv.invoice);
  if (st && st.found && (!cardPaid(env, st.status) || Math.round(st.amount * 100) !== o.amount_kzt * 100 || (st.currency && st.currency !== CURRENCY))) {
    await env.DB.prepare(`UPDATE card_invoices SET bank_status=?2, note='bank status does not confirm the payment', updated_at=?3 WHERE invoice=?1`).bind(inv.invoice, st.status + ' ' + st.amount, now).run();
    return 'not confirmed';
  }
  if (!(st && st.found) && !claim) return 'unknown';                 // no notification and the bank gave no answer: keep waiting
  if (!(st && st.found) && needStatus(env)) {                         // live: a notification without the bank's confirmation is not paid
    await env.DB.prepare(`UPDATE card_invoices SET note='notification received, waiting for the bank status', updated_at=?2 WHERE invoice=?1`).bind(inv.invoice, now).run();
    return 'waiting for bank status';
  }
  if (claim && claim.currency && String(claim.currency).toUpperCase() !== CURRENCY) return 'wrong currency';
  if (claim && Math.round(Number(claim.amount) * 100) !== o.amount_kzt * 100) return 'wrong amount';
  const ref = (st && st.reference) || (claim && claim.reference) || '', eid = (st && st.id) || (claim && claim.id) || '', bank = st && st.found ? st.status : 'POSTLINK';
  if (o.status === 'paid') { // paid already: by this invoice (a repeated notification) or by another payment (to be refunded by the seller)
    const mine = o.pay_method === 'card' && o.pay_ref === inv.invoice;
    await env.DB.prepare(`UPDATE card_invoices SET status=?2, epay_id=?3, reference=?4, bank_status=?5, updated_at=?6 WHERE invoice=?1`).bind(inv.invoice, mine ? 'paid' : 'duplicate', eid, ref, bank, now).run();
    return mine ? 'paid' : 'duplicate';
  }
  if (o.status !== 'pending' && o.status !== 'cancelled') return o.status;
  const lic = await issue(env, o);
  // a card payment that arrives for an order the customer cancelled a moment ago is still honoured: the money was taken
  const upd = await env.DB.prepare(`UPDATE orders SET status='paid', paid_at=?2, licence_id=?3, licence=?4, issued=?5, expires=?6, pay_method='card', pay_ref=?7 WHERE id=?1 AND status IN ('pending','cancelled')`)
    .bind(o.id, now, lic.id, lic.text, lic.today, lic.expires, inv.invoice).run();
  if (!upd.meta.changes) return cardSettle(env, inv, claim);
  await env.DB.prepare(`UPDATE card_invoices SET status='paid', epay_id=?2, reference=?3, bank_status=?4, verified=?5, updated_at=?6 WHERE invoice=?1`).bind(inv.invoice, eid, ref, bank, st && st.found ? 1 : 0, now).run();
  return 'paid';
}
// the bank's notification (postLink). It is believed only with the secret that was given to the bank for this invoice.
async function epayPostlink(req, env) {
  let b; try { b = await req.json(); } catch (e) { return json({ ok: false }, 400); }
  const invoice = String(b.invoiceId || b.invoiceID || '');
  const inv = /^\d{10}$/.test(invoice) ? await env.DB.prepare(`SELECT * FROM card_invoices WHERE invoice=?1`).bind(invoice).first() : null;
  if (!inv || !same(inv.secret_hash, b.secret_hash)) return json({ ok: false }, 403);
  if (String(b.code).toLowerCase() !== 'ok') {
    await env.DB.prepare(`UPDATE card_invoices SET status=CASE WHEN status='open' THEN 'failed' ELSE status END, note=?2, updated_at=?3 WHERE invoice=?1`).bind(invoice, String(b.reason || '').slice(0, 200) + ' (' + (b.reasonCode ?? '') + ')', iso(new Date())).run();
    return json({ ok: true });
  }
  const r = await cardSettle(env, inv, { amount: b.amount, currency: b.currency, reference: b.reference, id: b.id });
  return json({ ok: true, result: r });
}
// the customer is back from the bank's page, or pressed "check now": ask the bank about the invoices that are still open
async function cardCheck(env, o) {
  const open = await env.DB.prepare(`SELECT * FROM card_invoices WHERE order_id=?1 AND status='open' ORDER BY created_at DESC LIMIT 3`).bind(o.id).all();
  for (const inv of open.results || []) { const r = await cardSettle(env, inv, null); if (r === 'paid') break; }
}

// ---------- router ----------
export default {
  async fetch(req, env0) {
    const url = new URL(req.url), path = url.pathname;
    const env = env0;
    if (path.startsWith('/_pro/')) return new Response('Not found', { status: 404 }); // the Pro file is only given out through an order
    if (!path.startsWith('/api/')) return env.ASSETS.fetch(req);
    try {
      if (path === '/api/config' && req.method === 'GET') {
        const p = price(env), m = mode(env);
        return json({ open: open(env), mode: m, methods: methods(env), price_usd: p.usd, price_kzt: p.kzt, months: p.months, service: env.KASPI_SERVICE_NAME || '',
          seller: { name: env.SELLER_NAME || '', bin: env.SELLER_BIN || '', address: env.SELLER_ADDRESS || '', email: env.SELLER_EMAIL || '' } });
      }
      let m;
      if ((m = path.match(/^\/api\/kaspi\/([^/]+)$/))) return kaspiEndpoint(req, env, url, m[1]);
      if (mode(env) === 'off') return err(503, 'Checkout is not open yet.');
      await ready(env);
      if (path === '/api/epay/postlink' && req.method === 'POST') return epayPostlink(req, env);

      if (path === '/api/orders' && req.method === 'POST') return createOrder(req, env);

      if ((m = path.match(/^\/api\/orders\/([^/]+)(?:\/(licence|app|cancel|card|card-check))?$/))) {
        const o = await orderFor(env, m[1], url.searchParams.get('t'));
        if (!o) return err(404, 'Order not found. Check that the link is complete.');
        const st = effectiveStatus(o);
        if (!m[2] && req.method === 'GET') return json(publicOrder(o, env));
        if (m[2] === 'card' && req.method === 'POST') return cardStart(env, o, url);
        if (m[2] === 'card-check' && req.method === 'POST') { if (o.status !== 'paid') await cardCheck(env, o); return json(publicOrder(await orderFor(env, o.id, o.token), env)); }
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
