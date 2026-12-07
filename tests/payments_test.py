#!/usr/bin/env python3
"""Card payment rules of the order server (worker/index.js), against the mock bank. No browser needed.

    python3 tests/mock_epay.py 9911                                  (another terminal)
    npx wrangler dev --local --port 8787 --var PAYMENT_MODE:test --var EPAY_REQUIRE_STATUS:on \
        --var EPAY_OAUTH_URL:http://127.0.0.1:9911/oauth2/token --var EPAY_API_URL:http://127.0.0.1:9911 \
        --var EPAY_JS_URL:http://127.0.0.1:9911/payment-api.js
    python3 tests/payments_test.py

EPAY_REQUIRE_STATUS:on makes test mode behave as live mode does: a payment counts only when the bank's own status
check confirms it. Local addresses only; the order database is the local one.
"""
import json, re, sys, urllib.request, urllib.error

B, M = 'http://127.0.0.1:8787', 'http://127.0.0.1:9911'
results = []
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def check(name, ok, detail=''):
    results.append(bool(ok)); print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <- ' + str(detail)[:300]), flush=True)


def call(base, path, body=None, method=None):
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(base + path, data=data, method=method or ('POST' if data is not None else 'GET'), headers={'content-type': 'application/json'})
    try:
        with op.open(r, timeout=30) as x: raw = x.read(); s = x.status
    except urllib.error.HTTPError as e: raw = e.read(); s = e.code
    try: return s, json.loads(raw or b'{}')
    except ValueError: return s, raw


def new_order(name):
    s, d = call(B, '/api/orders', {'name': name, 'email': 'pay-test@example.com'})
    assert s == 201, (s, d)
    s, c = call(B, '/api/orders/%s/card?t=%s' % (d['id'], d['token']), {})
    assert s == 200, (s, c)
    return d, c['pay']['invoiceId']


def order(d): return call(B, '/api/orders/%s?t=%s' % (d['id'], d['token']))[1]
def licence(d): return call(B, '/api/orders/%s/licence?t=%s' % (d['id'], d['token']))
def recheck(d): return call(B, '/api/orders/%s/card-check?t=%s' % (d['id'], d['token']), {})[1]
def bank(**k): return call(M, '/mock/set', k)
def notify(inv, **k): return call(M, '/mock/notify', dict(invoiceId=inv, **k))[1]


s, cfg = call(B, '/api/config')
check('checkout open in test mode with card payment', cfg.get('open') and cfg.get('mode') == 'test' and cfg.get('methods', {}).get('card'), cfg)

# 1. the bank's status check cannot be read: a genuine notification alone does not pay the order
O, inv = new_order('Status Down')
bank(down=True, invoiceId=inv, status='CHARGE')
r = notify(inv)
check('notification with the right secret but no bank confirmation: order stays unpaid, no licence', order(O)['status'] == 'pending' and licence(O)[0] == 402 and 'waiting' in r.get('body', ''), (order(O)['status'], r))
bank(down=False)
o = recheck(O)
check('...when the bank answers again, the order page check confirms it and the licence is issued once', o['status'] == 'paid' and licence(O)[0] == 200, o.get('status'))
lic = licence(O)[1]; notify(inv); recheck(O)
check('...a repeated notification and a repeated check change nothing', licence(O)[1] == lic and order(O)['status'] == 'paid')

# 2. AUTH is a hold, not money received
O, inv = new_order('Only Authorised')
bank(invoiceId=inv, status='AUTH'); notify(inv); recheck(O)
check('bank status AUTH (amount held, not charged): not paid', order(O)['status'] == 'pending' and licence(O)[0] == 402, order(O)['status'])
bank(invoiceId=inv, status='CHARGE'); o = recheck(O)
check('...the same invoice after it is charged: paid', o['status'] == 'paid', o.get('status'))

# 3. currency
O, inv = new_order('Wrong Currency')
bank(invoiceId=inv, status='CHARGE', currency='USD'); notify(inv); recheck(O)
check('bank reports the right amount but in USD: not paid', order(O)['status'] == 'pending' and licence(O)[0] == 402, order(O)['status'])
O, inv = new_order('Claimed Currency')
bank(invoiceId=inv, status='CHARGE')
r = notify(inv, currency='USD')
check('notification claims another currency: refused', order(O)['status'] == 'pending' and 'wrong currency' in r.get('body', ''), r)

# 4. amount still checked
O, inv = new_order('Wrong Amount')
bank(invoiceId=inv, status='CHARGE'); r = notify(inv, amount=1)
check('notification with a wrong amount: refused', order(O)['status'] == 'pending' and licence(O)[0] == 402, r)

# 5. the ordinary payment
O, inv = new_order('Ordinary Buyer')
bank(invoiceId=inv, status='CHARGE'); r = notify(inv)
check('bank confirms CHARGE in tenge: paid at once, licence downloadable', order(O)['status'] == 'paid' and licence(O)[0] == 200, r)

# 6. preview addresses keep the checkout closed
cfg = open(__file__.replace('tests/payments_test.py', 'wrangler.jsonc'), encoding='utf-8').read()
prev = re.search(r'"previews"\s*:\s*\{.*?"PAYMENT_MODE"\s*:\s*"(\w+)"', cfg, re.S)
check('wrangler.jsonc: preview deployments run with PAYMENT_MODE "off"', prev and prev.group(1) == 'off', prev and prev.group(1))

bad = len(results) - sum(results)
print('\n%d of %d checks passed' % (sum(results), len(results)))
sys.exit(1 if bad else 0)
