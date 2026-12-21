#!/usr/bin/env python3
"""Esc keeps what was drawn (tools/patch_esc_keeps_drawing.py, 21 Dec 2026).

    python3 tests/esc_keeps_drawing_test.py [CHROME_PATH]

Starts its own static server on 127.0.0.1:8793 and draws lines and polylines by typing on the command line, then
stops them with Esc, the Cancel button or another command. Needs Python Playwright and Chrome
(default /usr/bin/google-chrome).
"""
import functools, http.server, pathlib, socketserver, sys, threading
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = 8793
URL = f'http://127.0.0.1:{PORT}/cad/app/'
CHROME = sys.argv[1] if len(sys.argv) > 1 else '/usr/bin/google-chrome'
results = []


def check(name, ok, detail=''):
    results.append(bool(ok))
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <- ' + str(detail)[:400]), flush=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


socketserver.TCPServer.allow_reuse_address = True
srv = socketserver.TCPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()


def typed(p, *entries):
    for s in entries:
        if s:   # an empty fill() would reach the editor as a Delete key and erase the selection
            p.fill('#cmdIn', s)
        p.press('#cmdIn', 'Enter')


def ents(p):
    return p.evaluate('S.ents.map(e => ({type: e.type, n: e.pts ? e.pts.length : 0, closed: !!e.closed}))')


def clear(p):
    p.evaluate('S.ents = []; S.sel.clear(); commit(); invalidate()')


with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
    p = b.new_context(viewport={'width': 1400, 'height': 900}).new_page()
    errs = []
    p.on('pageerror', lambda e: errs.append(str(e)))
    p.goto(URL)
    p.wait_for_function('typeof stopTool === "function" && typeof escapeAll === "function"')
    clear(p)

    # Line: three segments, then Esc
    typed(p, 'L', '0,0', '10,0', '10,10', '0,10')
    p.keyboard.press('Escape')
    e = ents(p)
    check('line + Esc: the 3 segments stay', [k['type'] for k in e] == ['line'] * 3, e)
    check('line + Esc: the command has ended', p.evaluate('T === null'))

    # Polyline: four points, then Esc
    clear(p)
    typed(p, 'PL', '0,0', '10,0', '10,10', '0,10')
    p.keyboard.press('Escape')
    e = ents(p)
    check('polyline + Esc: one open polyline with 4 points stays', e == [{'type': 'pline', 'n': 4, 'closed': False}], e)
    check('polyline + Esc: the command has ended', p.evaluate('T === null'))
    p.keyboard.press('Control+z')
    check('polyline + Esc, then Undo: the polyline is taken back in one step', ents(p) == [], ents(p))

    # Polyline with only its first point: Esc leaves nothing
    clear(p)
    typed(p, 'PL', '0,0')
    p.keyboard.press('Escape')
    check('polyline with one point + Esc: nothing is added', ents(p) == [], ents(p))

    # a second Esc after the polyline was kept does not add another one
    clear(p)
    typed(p, 'PL', '0,0', '5,0', '5,5')
    p.keyboard.press('Escape')
    p.keyboard.press('Escape')
    e = ents(p)
    check('polyline + Esc + Esc: still exactly one polyline', e == [{'type': 'pline', 'n': 3, 'closed': False}], e)

    # the Cancel button does the same as Esc
    clear(p)
    typed(p, 'PL', '0,0', '5,0', '5,5')
    p.evaluate('$("tbCancel").click()')
    e = ents(p)
    check('polyline + Cancel button: the polyline stays', e == [{'type': 'pline', 'n': 3, 'closed': False}], e)

    # starting another command keeps the polyline
    clear(p)
    typed(p, 'PL', '0,0', '5,0', '5,5')
    p.evaluate('start("circle")')
    e = ents(p)
    check('polyline, then another command: the polyline stays', e == [{'type': 'pline', 'n': 3, 'closed': False}], e)
    check('polyline, then another command: the new command runs', p.evaluate('T && T.name') == 'circle')
    p.keyboard.press('Escape')

    # Enter and C still work as before
    clear(p)
    typed(p, 'PL', '0,0', '5,0', '5,5', '')
    typed(p, 'PL', '0,0', '5,0', '5,5', 'C')
    e = ents(p)
    check('Enter and C finish polylines as before', e == [{'type': 'pline', 'n': 3, 'closed': False}, {'type': 'pline', 'n': 3, 'closed': True}], e)

    # Esc during a polyline started inside a running Move/Copy etc. is not touched: other commands end as before
    clear(p)
    typed(p, 'C', '0,0')
    p.keyboard.press('Escape')
    check('circle with only a centre + Esc: nothing is added', ents(p) == [], ents(p))

    check('no page errors', not errs, errs)
    b.close()

srv.shutdown()
print(f'{sum(results)}/{len(results)} passed')
sys.exit(0 if all(results) else 1)
