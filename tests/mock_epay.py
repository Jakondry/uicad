#!/usr/bin/env python3
"""Stand-in for Halyk ePay, for local tests only (the real test servers cannot be reached from the build sandbox).
It plays the three things the site uses: the token address, the payment page library and the status address.
The "payment page" is a tiny page with buttons Pay / Decline; Pay sends the postLink exactly as the bank does."""
import json, sys, threading, urllib.request, urllib.parse
from email.parser import BytesParser
from email.policy import default as _pol
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 9911
INV = {}     # invoice -> {secret_hash, amount, postLink, status}
LOG = []
STATE = {'down': False}   # down: the status address answers 503
def send(h, code, body, ctype='application/json'):
    b = body.encode() if isinstance(body, str) else body
    h.send_response(code); h.send_header('content-type', ctype); h.send_header('access-control-allow-origin', '*'); h.send_header('content-length', str(len(b))); h.end_headers(); h.wfile.write(b)
def postlink(inv, ok, amount=None, secret=None, currency=None):
    d = INV[inv]
    body = {"accountId": "", "amount": amount if amount is not None else d['amount'], "approvalCode": "178644" if ok else "", "cardMask": "440043...0128" if ok else "", "cardType": "VISA",
            "code": "ok" if ok else "error", "currency": currency or "KZT", "id": "mock-" + inv, "invoiceId": inv, "reason": "success" if ok else "Authentication failed", "reasonCode": 0 if ok else 473,
            "reference": "5043" + inv[-8:] if ok else "", "secret_hash": secret if secret is not None else d['secret_hash'], "secure": "yes" if ok else "no", "terminal": d.get('terminal', '')}
    req = urllib.request.Request(d['postLink'], data=json.dumps(body).encode(), headers={'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status, r.read().decode()
    except urllib.error.HTTPError as e: return e.code, e.read().decode()
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_OPTIONS(self): send(self, 200, '')
    def do_POST(self):
        u = urllib.parse.urlparse(self.path); n = int(self.headers.get('content-length') or 0); raw = self.rfile.read(n)
        if u.path == '/oauth2/token':
            msg = BytesParser(policy=_pol).parsebytes(b'Content-Type: ' + self.headers.get('content-type', '').encode() + b'\r\n\r\n' + raw)
            f = {p.get_param('name', header='content-disposition'): p.get_content().strip() for p in msg.iter_parts()} if msg.is_multipart() else dict(urllib.parse.parse_qsl(raw.decode()))
            g = lambda k: f.get(k) or ''
            if g('client_id') != 'test' or not g('client_secret'): return send(self, 401, '{"error":"invalid_client"}')
            if g('invoiceID'):
                INV[g('invoiceID')] = {'secret_hash': g('secret_hash'), 'amount': float(g('amount')), 'postLink': g('postLink'), 'terminal': g('terminal'), 'status': 'NEW'}
            LOG.append(('token', g('invoiceID'), g('scope')))
            return send(self, 200, json.dumps({"access_token": "tok-" + (g('invoiceID') or 'status'), "expires_in": 7200, "refresh_token": "", "scope": g('scope'), "token_type": "Bearer"}))
        q = json.loads(raw or b'{}')
        if u.path == '/mock/pay':      # what the bank's page does when the customer pays
            inv = q['invoiceId']; ok = q.get('ok', True)
            if q.get('lost'): INV[inv]['status'] = 'CHARGE'; return send(self, 200, '{"lost":true}')       # paid, but the notification never arrives
            INV[inv]['status'] = 'CHARGE' if ok else 'REJECT'
            s, b = postlink(inv, ok); return send(self, 200, json.dumps({'postlink': s, 'body': b}))
        if u.path == '/mock/forge':    # a notification that does not come from the bank
            inv = q['invoiceId']; s, b = postlink(inv, True, q.get('amount'), q.get('secret', 'WRONGWRONGWRONG1')); return send(self, 200, json.dumps({'postlink': s, 'body': b}))
        if u.path == '/mock/set':       # test hook: change what the status address reports, or make it fail
            if 'down' in q: STATE['down'] = bool(q['down'])
            if q.get('invoiceId'):
                d = INV[q['invoiceId']]
                for k in ('status', 'currency'):
                    if k in q: d[k] = q[k]
            return send(self, 200, '{}')
        if u.path == '/mock/notify':    # a genuine notification (right secret) with chosen fields, without changing the bank's state
            inv = q['invoiceId']; s, b = postlink(inv, True, q.get('amount'), None, q.get('currency')); return send(self, 200, json.dumps({'postlink': s, 'body': b}))
        if u.path == '/mock/repeat':
            s, b = postlink(q['invoiceId'], True); return send(self, 200, json.dumps({'postlink': s, 'body': b}))
        send(self, 404, '{}')
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == '/payform/payment-api.js':
            js = """window.halyk={pay:function(o){sessionStorage.setItem('mockPay',JSON.stringify(o));
              var d=document.createElement('div');d.id='mockBank';d.style.cssText='position:fixed;inset:0;background:#fff;color:#000;z-index:99;padding:40px;font:18px sans-serif';
              d.innerHTML='<h1>Mock bank payment page</h1><p>Invoice '+o.invoiceId+', '+o.amount+' '+o.currency+'</p><p>'+o.description+'</p><button id="mockOk">Pay</button> <button id="mockNo">Decline</button> <button id="mockLost">Pay, notification lost</button>';
              document.body.appendChild(d);
              function go(body,link){fetch('http://127.0.0.1:%d/mock/pay',{method:'POST',body:JSON.stringify(body)}).then(function(){location.href=link;});}
              document.getElementById('mockOk').onclick=function(){go({invoiceId:o.invoiceId,ok:true},o.backLink)};
              document.getElementById('mockNo').onclick=function(){go({invoiceId:o.invoiceId,ok:false},o.failureBackLink)};
              document.getElementById('mockLost').onclick=function(){go({invoiceId:o.invoiceId,lost:true},o.backLink)};}};""" % PORT
            return send(self, 200, js, 'text/javascript')
        if u.path.startswith('/check-status/payment/transaction/'):
            inv = u.path.rsplit('/', 1)[1]; d = INV.get(inv)
            if STATE['down']: return send(self, 503, '{}')
            if not self.headers.get('authorization', '').startswith('Bearer '): return send(self, 401, '{}')
            if not d or d['status'] == 'NEW': return send(self, 200, json.dumps({"resultCode": "102", "resultMessage": "Invoice not found"}))
            return send(self, 200, json.dumps({"resultCode": "100", "resultMessage": "Success", "transaction": {"id": "mock-" + inv, "invoiceID": inv, "amount": d['amount'], "currency": d.get('currency', 'KZT'), "reference": "5043" + inv[-8:], "statusName": d['status']}}))
        if u.path == '/mock/state': return send(self, 200, json.dumps({'invoices': INV, 'log': LOG}))
        send(self, 404, '{}')
ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
