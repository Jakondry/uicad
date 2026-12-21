#!/usr/bin/env python3
"""Area of a polyline in the Properties panel (tools/patch_polyline_area.py, 21 Dec 2026).

    python3 tests/polyline_area_test.py [CHROME_PATH]

Starts its own static server on 127.0.0.1:8792 and draws polylines in the editor by typing on its command line, as a
user would: PL, the points, then Enter (open) or C (closed). Needs Python Playwright and Chrome
(default /usr/bin/google-chrome).
"""
import functools, http.server, pathlib, re, socketserver, sys, threading
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = 8792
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


def draw(p, pts, finish):
    """draws a polyline through pts; finish is '' (Enter: open) or 'C' (close). Returns the new object's id"""
    n = p.evaluate('S.ents.length')
    p.evaluate('S.sel.clear(); renderProps()')
    typed(p, 'PL', *[f'{x},{y}' for x, y in pts], finish)
    p.wait_for_function('n => S.ents.length > n', arg=n)
    return p.evaluate('S.ents[S.ents.length - 1].id')


def props(p, ids):
    p.evaluate('ids => { S.sel.clear(); ids.forEach(i => S.sel.add(i)); renderProps(); }', ids)
    rows = p.evaluate('''() => { const el = $("props"), r = {}; const kids = [...el.querySelector(".props").children];
        for (let i = 0; i + 1 < kids.length; i += 2) r[kids[i].textContent.trim()] = (kids[i + 1].value ?? kids[i + 1].textContent).toString().trim();
        return r; }''')
    return rows


def num(s):
    return float(re.sub(r'[^\d.\-]', '', s))


with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])
    p = b.new_context(viewport={'width': 1400, 'height': 900}).new_page()
    errs = []
    p.on('pageerror', lambda e: errs.append(str(e)))
    p.goto(URL)
    p.wait_for_function('typeof renderProps === "function" && typeof plineArea === "function"')
    p.evaluate('S.ents = []; S.sel.clear(); S.prec = 3; setPrec(3); invalidate()')  # start from an empty drawing

    # an open L-shape finished with Enter: 6 x 4 rectangle minus a 3 x 2 corner = 18
    lshape = [(0, 0), (6, 0), (6, 2), (3, 2), (3, 4), (0, 4)]
    a = draw(p, lshape, '')
    r = props(p, [a])
    check('open polyline: Properties shows "Area (if closed)"', 'Area (if closed)' in r, r)
    check('open polyline: area is 18', abs(num(r.get('Area (if closed)', 'nan')) - 18) < 1e-6, r)
    check('open polyline: Length unchanged (open path, 6+2+3+2+3 = 16)', abs(num(r.get('Length', 'nan')) - 16) < 1e-6, r)

    # the same shape ended back on its first point and finished with Enter: plain "Area"
    b2 = draw(p, lshape + [(0, 0)], '')
    r = props(p, [b2])
    check('polyline ending on its first point: plain "Area" = 18', 'Area' in r and 'Area (if closed)' not in r and abs(num(r['Area']) - 18) < 1e-6, r)

    # closed with C: plain "Area", as before
    c = draw(p, [(10, 0), (14, 0), (14, 5), (10, 5)], 'C')
    r = props(p, [c])
    check('closed polyline (C): "Area" = 20', 'Area' in r and abs(num(r['Area']) - 20) < 1e-6, r)

    # two points only: no area row
    d = draw(p, [(20, 0), (25, 0)], '')
    r = props(p, [d])
    check('polyline with 2 vertices: no area row', not any(k.startswith('Area') for k in r), r)

    # ticking Closed on the open one keeps the area, now called "Area"
    p.evaluate('id => { S.sel.clear(); S.sel.add(id); renderProps(); }', a)
    p.check('#props input[data-k="closed"]')
    r = props(p, [a])
    check('open polyline after ticking Closed: "Area" = 18', 'Area' in r and abs(num(r['Area']) - 18) < 1e-6, r)

    # several selected: total area of every closed shape (18 + 18 + 20), the 2-point one adds nothing
    r = props(p, [a, b2, c, d])
    check('several selected: "Total area" = 56', abs(num(r.get('Total area', 'nan')) - 56) < 1e-6, r)
    r = props(p, [d])
    check('one object with no area: no "Total area"', 'Total area' not in r, r)

    # the CSV export keeps an empty Area for an open polyline
    e = draw(p, [(30, 0), (34, 0), (34, 3)], '')
    csv = p.evaluate('id => { const k = S.ents.find(x => x.id === id); return entArea(k); }', e)
    check('CSV area of an open polyline stays empty (entArea null)', csv is None, csv)

    check('no script errors', not errs, errs)
    b.close()
srv.shutdown()
print(f'\n{sum(results)} of {len(results)} checks passed')
sys.exit(0 if all(results) else 1)
