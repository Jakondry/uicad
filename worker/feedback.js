// Feedback for uiproject.kz and UI-CAD Online.
//
// Public:  POST /api/feedback                      save one submission (no account)
// Staff:   GET  /api/feedback/admin/items          list, filters ?category= and ?status=
//          POST /api/feedback/admin/items/<id>     {status}
//          POST /api/feedback/admin/key            replace the caller's access key, returns the new one once
// Staff requests carry "Authorization: Bearer <access key>"; only the SHA-256 of a key is stored (table staff_keys).
// Nothing but the form fields, the source and the editor build is stored: no IP address, no browser details.

export const CATEGORIES = { problem: 'Report a problem', idea: 'Suggest an improvement', other: 'Other' };
export const SOURCES = { website: 'Website', editor: 'UI-CAD editor' };
export const STATUSES = ['New', 'In progress', 'Closed'];
const MAX_MESSAGE = 4000, MAX_EMAIL = 120, MAX_VERSION = 60;
const MAX_BODY = 32000;         // bytes of the whole request; 4000 characters of any script plus the other fields fit
const HOURLY_CAP = 60;          // all visitors together; protects the table from a flood
const PER_VISITOR = 6, PER_VISITOR_MS = 10 * 60e3;  // counted in memory only, never stored
const EDIT_WINDOW_MS = 60 * 60e3; // a retry may still correct its own text for this long

const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS feedback (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, source TEXT NOT NULL, app_version TEXT, category TEXT NOT NULL, message TEXT NOT NULL, email TEXT, status TEXT NOT NULL DEFAULT 'New', updated_at TEXT)`,
  `CREATE INDEX IF NOT EXISTS feedback_created ON feedback(created_at)`,
  `CREATE TABLE IF NOT EXISTS staff_keys (id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL, key_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL)`,
];
let schemaReady = null;
const ready = env => schemaReady || (schemaReady = env.DB.batch(SCHEMA.map(s => env.DB.prepare(s))).catch(e => { schemaReady = null; throw e; }));

export const json = (o, status = 200) => new Response(JSON.stringify(o), { status, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-robots-tag': 'noindex',
  'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'cross-origin-resource-policy': 'same-origin' } });
const err = (status, message) => json({ error: message }, status);
const b64u = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
async function sha256(text) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map(b => b.toString(16).padStart(2, '0')).join('');
}
const clean = s => String(s == null ? '' : s).replace(/\r\n?/g, '\n').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, '');

// Reads a request body, but never more than `max` bytes: null when it is longer. The declared length is checked first,
// so an oversized upload is refused without being read into memory.
async function readCapped(req, max) {
  if (Number(req.headers.get('content-length') || 0) > max) return null;
  if (!req.body) return '';
  const reader = req.body.getReader(), parts = []; let n = 0;
  for (;;) {
    const { done, value } = await reader.read(); if (done) break;
    n += value.byteLength; if (n > max) { try { await reader.cancel(); } catch (e) {} return null; }
    parts.push(value);
  }
  const all = new Uint8Array(n); let o = 0; for (const p of parts) { all.set(p, o); o += p.byteLength; }
  return new TextDecoder().decode(all);
}

// Cloudflare's rate limiter (bindings in wrangler.jsonc). It counts per visitor address at the edge, across all instances
// of this Worker; the address is the key of a counter that lives for a minute and is stored nowhere by this site.
// Without the binding (an old configuration) the answer is "not limited".
async function overLimit(limiter, key) {
  if (!limiter || !key) return false;
  try { return !(await limiter.limit({ key })).success; } catch (e) { return false; }
}

// The sender's network, used only as the key of a counter: an IPv4 address, or the first half (/64) of an IPv6 address,
// because one subscriber usually holds a whole /64 and could otherwise use a new address for every request.
export function network(req) {
  const ip = (req.headers.get('cf-connecting-ip') || '').trim().toLowerCase();
  if (!ip.includes(':') || ip.includes('.')) return ip;
  const [head, tail] = ip.split('::');
  const a = head ? head.split(':') : [], b = tail ? tail.split(':') : [];
  const groups = tail === undefined ? a : [...a, ...Array(Math.max(0, 8 - a.length - b.length)).fill('0'), ...b];
  return groups.slice(0, 4).map(g => g.replace(/^0+(?=.)/, '')).join(':') + '::/64';
}

const recent = new Map(); // network -> times of the last new submissions, in this Worker instance's memory only
async function tooFast(req, env) {
  const who = network(req), now = Date.now();
  if (!who) return false;
  const t = (recent.get(who) || []).filter(x => now - x < PER_VISITOR_MS);
  if (t.length >= PER_VISITOR) { recent.set(who, t); return true; }
  if (await overLimit(env.FB_RATE, 'fb:' + who)) return true; // another instance of the Worker may hold this visitor's earlier submissions
  t.push(now); recent.set(who, t);
  if (recent.size > 2000) for (const [k, v] of recent) if (!v.some(x => now - x < PER_VISITOR_MS)) recent.delete(k);
  return false;
}

async function submit(req, env, url) {
  const origin = req.headers.get('origin');
  if (origin && origin !== url.origin) return err(403, 'This form can only be sent from uiproject.kz.');
  if (!/^application\/json\b/i.test(req.headers.get('content-type') || '')) return err(415, 'The form could not be read.');
  let text; try { text = await readCapped(req, MAX_BODY); } catch (e) { return err(400, 'The form could not be read.'); }
  if (text === null) return err(413, 'The message is too long. Please shorten it to ' + MAX_MESSAGE + ' characters.');
  let b; try { b = JSON.parse(text); } catch (e) { return err(400, 'The form could not be read.'); }
  if (!b || typeof b !== 'object') return err(400, 'The form could not be read.');

  const id = String(b.id || '').toLowerCase();
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id)) return err(400, 'The form could not be read. Reload the page and try again.');
  const category = CATEGORIES[b.category], source = SOURCES[b.source];
  if (!category) return err(400, 'Choose a category.');
  if (!source) return err(400, 'The form could not be read.');
  const message = clean(b.message).trim();
  if (!message) return err(400, 'Write your message first.');
  if (message.length > MAX_MESSAGE) return err(400, 'The message is too long. Please shorten it to ' + MAX_MESSAGE + ' characters.');
  const email = clean(b.email).trim();
  if (email && (email.length > MAX_EMAIL || !/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email))) return err(400, 'The email address looks wrong. Correct it, or leave the field empty.');
  const version = clean(b.version).replace(/\s+/g, ' ').trim().slice(0, MAX_VERSION);
  if (b.hp) return json({ ok: true }); // a field people cannot see was filled in: an automatic sender. Nothing is saved.

  // A readable form reaches the database from here on. Count it first, retries and corrections of a saved form included,
  // so that rewriting one record over and over cannot use up the database either (FB_BURST: 20 a minute per network).
  if (await overLimit(env.FB_BURST, 'form:' + network(req))) return err(429, 'Too many messages are arriving right now. Please try again in a few minutes.');

  await ready(env);
  const now = new Date(), nowIso = now.toISOString();
  const seen = await env.DB.prepare(`SELECT (SELECT COUNT(*) FROM feedback WHERE created_at > ?1) AS n, (SELECT COUNT(*) FROM feedback WHERE id = ?2) AS have`)
    .bind(new Date(now - 3600e3).toISOString(), id).first();
  if (!seen.have && (seen.n >= HOURLY_CAP || await tooFast(req, env))) return err(429, 'Too many messages are arriving right now. Please try again in a few minutes.');

  // One record per form: a retry or a double click with the same id never adds a second row.
  // While the record is still new, a retry may replace its text (the visitor corrected it after a failed attempt).
  await env.DB.prepare(`INSERT INTO feedback (id, created_at, source, app_version, category, message, email, status) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, 'New')
    ON CONFLICT(id) DO UPDATE SET category = excluded.category, message = excluded.message, email = excluded.email
    WHERE feedback.status = 'New' AND feedback.created_at > ?8`)
    .bind(id, nowIso, source, version || null, category, message, email || null, new Date(now - EDIT_WINDOW_MS).toISOString()).run();
  const row = await env.DB.prepare(`SELECT id FROM feedback WHERE id = ?1`).bind(id).first();
  if (!row) return err(500, 'Your feedback could not be saved. Please try again.');
  return json({ ok: true });
}

async function staff(req, env) {
  const m = /^Bearer\s+([A-Za-z0-9_-]{24,200})$/.exec(req.headers.get('authorization') || '');
  if (!m) return null;
  await ready(env);
  return await env.DB.prepare(`SELECT id, label FROM staff_keys WHERE key_hash = ?1`).bind(await sha256(m[1])).first();
}

async function list(env, url) {
  const where = [], args = [];
  const category = url.searchParams.get('category'), status = url.searchParams.get('status');
  if (category) { if (!Object.values(CATEGORIES).includes(category)) return err(400, 'Unknown category.'); args.push(category); where.push(`category = ?${args.length}`); }
  if (status) { if (!STATUSES.includes(status)) return err(400, 'Unknown status.'); args.push(status); where.push(`status = ?${args.length}`); }
  const w = where.length ? ' WHERE ' + where.join(' AND ') : '';
  const [items, counts] = await env.DB.batch([
    env.DB.prepare(`SELECT id, created_at, source, app_version, category, message, email, status, updated_at FROM feedback${w} ORDER BY created_at DESC, id LIMIT 500`).bind(...args),
    env.DB.prepare(`SELECT status, COUNT(*) AS n FROM feedback GROUP BY status`),
  ]);
  const c = { 'New': 0, 'In progress': 0, 'Closed': 0 };
  for (const r of counts.results) c[r.status] = r.n;
  return json({ items: items.results, counts: c, limit: 500 });
}

async function setStatus(req, env, id) {
  let b; try { const t = await readCapped(req, 1000); b = t === null ? null : JSON.parse(t); } catch (e) { return err(400, 'The request could not be read.'); }
  const status = b && b.status;
  if (!STATUSES.includes(status)) return err(400, 'Unknown status.');
  const r = await env.DB.prepare(`UPDATE feedback SET status = ?1, updated_at = ?2 WHERE id = ?3`).bind(status, new Date().toISOString(), id).run();
  if (!r.meta.changes) return err(404, 'This item no longer exists.');
  return json({ ok: true, item: await env.DB.prepare(`SELECT id, status, updated_at FROM feedback WHERE id = ?1`).bind(id).first() });
}

async function newKey(env, who) {
  const key = b64u(crypto.getRandomValues(new Uint8Array(32)));
  await env.DB.prepare(`UPDATE staff_keys SET key_hash = ?1, created_at = ?2 WHERE id = ?3`).bind(await sha256(key), new Date().toISOString(), who.id).run();
  return json({ ok: true, key });
}

export async function handleFeedback(req, env, url) {
  const p = url.pathname.replace(/\/+$/, ''), m = req.method;
  if (p === '/api/feedback') return m === 'POST' ? submit(req, env, url) : err(405, 'Use the feedback form.');
  if (!p.startsWith('/api/feedback/admin/')) return err(404, 'Not found.');
  // staff requests, with a right or a wrong key: at most 60 a minute from one address, so key guessing cannot load the database
  if (await overLimit(env.ADMIN_RATE, 'adm:' + network(req))) return err(429, 'Too many requests. Wait a minute and try again.');
  const who = await staff(req, env);
  if (!who) { console.warn('feedback table: request with a missing or wrong access key'); return err(401, 'The access key is not valid.'); }
  if (p === '/api/feedback/admin/items' && m === 'GET') return list(env, url);
  const it = /^\/api\/feedback\/admin\/items\/([0-9a-f-]{36})$/.exec(p);
  if (it && m === 'POST') return setStatus(req, env, it[1]);
  if (p === '/api/feedback/admin/key' && m === 'POST') return newKey(env, who);
  return err(404, 'Not found.');
}
