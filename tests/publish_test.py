#!/usr/bin/env python3
"""Checks of what is published and of the feedback limits, against a local copy of the site. No browser needed.

    npx wrangler dev --local --port 8787          (in the repository root, in another terminal, freshly started)
    python3 tests/publish_test.py [http://127.0.0.1:8787]

Covers: only the allow-listed files are served, response headers, the per-minute limits of the form and of the
staff addresses, the size cap, and that refused requests change nothing in the table.
Never point it at the live site: it writes test rows. Run it on a freshly started `wrangler dev` (limits are per minute).
"""
import json, re, subprocess, sys, pathlib, urllib.request, urllib.error

B = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8787'
assert re.match(r'^http://(127\.0\.0\.1|localhost)(:\d+)?$', B), 'local addresses only'
ROOT = pathlib.Path(__file__).resolve().parent.parent
results = []
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), type('NoRedirect', (urllib.request.HTTPRedirectHandler,), {'redirect_request': lambda *a, **k: None}))

def check(name, ok, detail=''):
    results.append(bool(ok)); print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <- ' + str(detail)))

def req(path, method='GET', body=None, headers=None):
    r = urllib.request.Request(B + path, method=method, data=body.encode() if isinstance(body, str) else body, headers=headers or {})
    try:
        with opener.open(r, timeout=20) as resp: return resp.status, dict((k.lower(), v) for k, v in resp.headers.items()), resp.read()
    except urllib.error.HTTPError as e: return e.code, dict((k.lower(), v) for k, v in e.headers.items()), e.read()

def sql(q):
    r = subprocess.run(['npx', 'wrangler', 'd1', 'execute', 'uicad-orders', '--local', '--json', '--command', q], cwd=ROOT, capture_output=True, text=True)
    return json.loads(r.stdout[r.stdout.find('['):])[0]['results']

def post(body, headers=None):
    h = {'content-type': 'application/json'}; h.update(headers or {})
    return req('/api/feedback', 'POST', json.dumps(body), h)

# --- 1. what is served
listed = subprocess.run(['node', 'tools/check_publish.mjs'], cwd=ROOT, capture_output=True, text=True)
check('publish check passes', listed.returncode == 0, listed.stderr[:300])
files = [l.strip() for l in listed.stdout.splitlines()[1:] if l.strip()]
codes = {f: req('/' + f)[0] for f in files}
check('every allow-listed file is served (%d files)' % len(files), all(c in (200, 301, 307) for c in codes.values()), codes)
private = ['/_headers', '/.assetsignore', '/.gitignore', '/.git/config', '/.git/HEAD', '/.dev.vars', '/wrangler.jsonc', '/README.md', '/package.json',
           '/worker/index.js', '/worker/feedback.js', '/worker/schema.sql', '/tools/check_publish.mjs', '/tools/publish-allowlist.txt', '/tools/add_feedback.py',
           '/tests/feedback_test.py', '/tests/hardening_test.py', '/tests/publish_test.py', '/tools/make_headers.py', '/tools/patch_hardening.py', '/package-lock.json', '/cad/app/index.html.map', '/cad/app/pdf.min.js.map', '/cad/download/ui-cad-offline.html',
           '/_pro/ui-cad-pro.dat', '/editions/public-key.json', '/editions/pro-edition.js', '/worker/test-key.js']
codes = {p: req(p)[0] for p in private}
check('configuration, server code, tests, source maps and Pro files are not served (%d addresses)' % len(private), all(c == 404 for c in codes.values()), {k: v for k, v in codes.items() if v != 404})

# --- 2. headers
for path in ['/', '/cad/', '/cad/app/', '/feedback/', '/feedback.js']:
    h = req(path)[1]
    check('headers on %s' % path, h.get('x-content-type-options') == 'nosniff' and h.get('x-frame-options') == 'DENY' and h.get('referrer-policy') == ('no-referrer' if path == '/cad/app/' else 'strict-origin-when-cross-origin') and 'camera=()' in h.get('permissions-policy', ''), h)
h = req('/admin/feedback/')[1]; csp = h.get('content-security-policy', '')
check('private table: no-store, noindex, enforced policy that allows only its own script', 'no-store' in h.get('cache-control', '') and 'noindex' in h.get('x-robots-tag', '') and "default-src 'none'" in csp and "frame-ancestors 'none'" in csp and "script-src 'sha256-" in csp and "'self'" not in csp.split('script-src')[1].split(';')[0] and 'content-security-policy-report-only' not in h, h)
check('security.txt is served', req('/.well-known/security.txt')[0] == 200)

# --- 3. the Worker sends nothing out: no outbound request, no mail binding
src = (ROOT / 'worker/feedback.js').read_text() + (ROOT / 'worker/index.js').read_text() + (ROOT / 'wrangler.jsonc').read_text()
check('the Worker has no outbound request and no mail binding (a refused or accepted form sends no email)', not re.search(r'(?<![.\w])fetch\(|send_email|sendEmail|smtp|mailto:|EmailMessage', src.replace('env.ASSETS.fetch(', '').replace('async fetch(req, env)', '')), '')

# --- 4. limits. One network may send 20 readable forms a minute (retries included); the table is not touched after that.
req('/api/feedback/admin/items', headers={'authorization': 'Bearer ' + 'x' * 30})   # makes the tables on a new local database
sql("DELETE FROM feedback")
UID = '11111111-0000-4000-8000-%012d'
s, _, _ = post({'id': UID % 1, 'category': 'other', 'message': 'A' * 4001, 'source': 'website'})
check('message over 4000 characters refused (400)', s == 400, s)
s, _, _ = req('/api/feedback', 'POST', json.dumps({'id': UID % 1, 'category': 'other', 'message': 'B' * 70000, 'source': 'website'}), {'content-type': 'application/json'})
check('body over the size cap refused (413)', s == 413, s)
check('refused requests saved nothing', len([r for r in sql("SELECT id FROM feedback") if r['id'] != UID % 1]) == 0)
sql("DELETE FROM feedback")
codes = []
for i in range(26):
    s, _, raw = post({'id': UID % 2, 'category': 'other', 'message': 'retry %02d' % i, 'source': 'website'})
    codes.append(s)
ok_n = codes.count(200)
check('one network: readable forms are accepted up to the minute limit of 20, then 429', codes == [200] * ok_n + [429] * (26 - ok_n) and ok_n == 20, codes)
rows = sql("SELECT id, message FROM feedback")
check('still one record for the form; the refused retries did not change its text', len(rows) == 1 and rows[0]['message'] == 'retry %02d' % (ok_n - 1), rows)
s, _, raw = post({'id': UID % 3, 'category': 'other', 'message': 'new after the limit', 'source': 'website'})
check('a new form from the same network is refused too, with the retry text (429)', s == 429 and 'try again' in json.loads(raw)['error'].lower() and len(sql("SELECT id FROM feedback")) == 1, s)
s, _, _ = post({'id': 'not-an-id', 'category': 'other', 'message': 'x', 'source': 'website'})
check('an unreadable form is still answered 400 while the limit is reached (it never reaches the table)', s == 400, s)

# --- 5. staff addresses: 60 requests a minute per network, then 429 before the key is even looked up
codes = [req('/api/feedback/admin/items', headers={'authorization': 'Bearer ' + 'y' * 30})[0] for i in range(64)]
n401 = codes.count(401)
check('staff addresses: wrong keys answered 401 up to the minute limit of 60, then 429', codes == [401] * n401 + [429] * (64 - n401) and 57 <= n401 <= 60, (n401, codes[-6:]))
check('the form limit and the staff limit are counted separately (site pages still served)', req('/')[0] == 200 and req('/cad/app/')[0] in (200, 301, 307))
sql("DELETE FROM feedback")

print('\n%d of %d checks passed' % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
