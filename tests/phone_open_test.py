#!/usr/bin/env python3
"""Opening DWG and DXF files from a phone (tools/patch_phone_open.py, 9 Dec 2026).

    python3 tests/phone_open_test.py [CHROME_PATH]

Starts its own static server on 127.0.0.1:8791 and runs the editor as an Android phone, an iPhone, an iPad that
calls itself a Mac, and a desktop. Needs Python Playwright and Chrome (default /usr/bin/google-chrome).
The DWG and DXF files are written by the editor itself from its example drawing. Phones hand files over under odd
names and types (image/vnd.dwg, application/octet-stream, no extension at all), so each is tried.
"""
import functools, http.server, pathlib, socketserver, sys, threading
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = 8791
URL = f'http://127.0.0.1:{PORT}/cad/app/'
CHROME = sys.argv[1] if len(sys.argv) > 1 else '/usr/bin/google-chrome'
DEVICES = {
    'android': dict(user_agent='Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36',
                    viewport={'width': 412, 'height': 915}, is_mobile=True, has_touch=True, phone=True),
    'iphone': dict(user_agent='Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1',
                   viewport={'width': 393, 'height': 852}, is_mobile=True, has_touch=True, phone=True),
    'ipad-as-mac': dict(user_agent='Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15',
                        viewport={'width': 820, 'height': 1180}, is_mobile=False, has_touch=True, phone=True, touch_points=5),
    'desktop': dict(user_agent=None, viewport={'width': 1400, 'height': 900}, is_mobile=False, has_touch=False, phone=False),
}
CASES = [('plan.dwg', 'image/vnd.dwg', 'dwg'), ('plan.dwg', 'application/octet-stream', 'dwg'), ('PLAN.DWG', '', 'dwg'),
         ('1000012345', 'application/octet-stream', 'dwg'), ('plan.dxf', 'image/vnd.dxf', 'dxf'), ('msf:31', '', 'dxf')]
results = []


def check(name, ok, detail=''):
    results.append(bool(ok))
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <- ' + str(detail)[:300]), flush=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


socketserver.TCPServer.allow_reuse_address = True
srv = socketserver.TCPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()


def last_result(p, start):
    p.wait_for_function('n => [...$("log").children].slice(n).some(d => /^(Opened|Could not)/.test(d.textContent))', arg=start, timeout=60000)
    return p.evaluate('n => [...$("log").children].slice(n).map(d => d.textContent).join(" | ")', start)


with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
    files = None
    for dn, d in DEVICES.items():
        opts = {k: v for k, v in d.items() if k not in ('phone', 'touch_points') and v is not None}
        ctx = b.new_context(**opts)
        if d.get('touch_points'):   # a real iPad reports 5 touch points; Chrome's touch emulation reports 1
            ctx.add_init_script(f'Object.defineProperty(Navigator.prototype, "maxTouchPoints", {{get: () => {d["touch_points"]}}})')
        p = ctx.new_page()
        errs = []
        p.on('pageerror', lambda e: errs.append(str(e)))
        p.goto(URL)
        p.wait_for_function('typeof buildFile === "function"')
        if files is None:
            files = {k: bytes(p.evaluate('async k => { $("cadVer").value = "2018"; return Array.from(await buildFile(k)); }', k)) for k in ('dwg', 'dxf')}
            check('the editor writes a DWG 2018 and a DXF', files['dwg'][:6] == b'AC1032' and b'SECTION' in files['dxf'][:200], files['dwg'][:6])
        acc = p.evaluate('$("fileIn").getAttribute("accept")')
        if d['phone']:
            check(f'[{dn}] Open file box lists every file (no extension filter that greys out drawings)', acc is None, acc)
        else:
            check(f'[{dn}] Open file box keeps its DWG/DXF filter on a desktop', acc and '.dwg' in acc, acc)
        for name, mime, k in CASES:
            n = p.evaluate('$("log").children.length')
            p.set_input_files('#fileIn', files=[{'name': name, 'mimeType': mime or 'application/octet-stream', 'buffer': files[k]}])
            t = last_result(p, n)
            check(f'[{dn}] Open file: {name} ({mime or "no type"}) opens', 'Opened ' + name in t and 'Could not' not in t, t)
        # a drawing picked in the Attach PDF / image box
        n = p.evaluate('$("log").children.length')
        p.set_input_files('#imgIn', files=[{'name': 'plan.dwg', 'mimeType': 'image/vnd.dwg', 'buffer': files['dwg']}])
        t = last_result(p, n)
        check(f'[{dn}] Attach box: a DWG is opened as a drawing', 'Opened plan.dwg' in t and 'not a PDF' not in t, t)
        # a file that is neither picture nor drawing is still refused in the picture box
        n = p.evaluate('$("log").children.length')
        p.set_input_files('#imgIn', files=[{'name': 'notes.txt', 'mimeType': 'text/plain', 'buffer': b'hello'}])
        t = last_result(p, n)
        check(f'[{dn}] Attach box: a text file is still refused', 'Could not attach' in t, t)
        check(f'[{dn}] no script errors', not errs, errs)
        ctx.close()
    b.close()
srv.shutdown()
print(f'\n{sum(results)} of {len(results)} checks passed')
sys.exit(0 if all(results) else 1)
