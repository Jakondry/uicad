#!/usr/bin/env python3
"""Acceptance checks for UI-CAD Online and UI-CAD Pro.

Needs the site running locally in test mode:  npx wrangler dev --local --port 8787
and a fresh Pro build:                         python3 tools/build_pro.py
Run:  python3 tests/acceptance.py      Results: tests/out/acceptance.json
"""
import json, pathlib, re, subprocess, sys, time, urllib.request, urllib.parse, concurrent.futures
from playwright.sync_api import sync_playwright
import pdfplumber

B = 'http://127.0.0.1:8787'
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / 'tests' / 'out'; OUT.mkdir(exist_ok=True)
MM = 72 / 25.4
results = []

def check(group, name, ok, detail=''):
    results.append({'group': group, 'check': name, 'pass': bool(ok), 'detail': str(detail)})
    print(('PASS ' if ok else 'FAIL ') + group + ' | ' + name + (' | ' + str(detail) if detail else ''))
    return ok

def get(path):
    with urllib.request.urlopen(B + path, timeout=20) as r: return r.read().decode()
def api(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), method=method or ('POST' if body is not None else 'GET'), headers={'content-type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status, json.loads(r.read().decode() or '{}')
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read().decode() or '{}')
def kaspi(**q): return get('/api/kaspi/test?' + urllib.parse.urlencode(q))
def new_order(name='Test Engineer', email='test@example.com', renew=''):
    s, d = api('/api/orders', {'name': name, 'email': email, 'renew': renew}); assert s == 201, d; return d
def order(d): return api('/api/orders/%s?t=%s' % (d['id'], d['token']))[1]
def lic_of(d): return get('/api/orders/%s/licence?t=%s' % (d['id'], d['token']))
def node_lic(expires, *more): return subprocess.run(['node', 'tests/make_licence.mjs', expires, *more], cwd=ROOT, capture_output=True, text=True, check=True).stdout
txn = int(time.time()) * 1000
def next_txn():
    global txn; txn += 7; return str(txn)

DXF = OUT / 'bracket.dxf'
DXF.write_text("0\nSECTION\n2\nENTITIES\n0\nLINE\n8\n0\n10\n0\n20\n0\n11\n200\n21\n0\n0\nLINE\n8\n0\n10\n200\n20\n0\n11\n200\n21\n120\n0\nCIRCLE\n8\n0\n10\n100\n20\n60\n40\n25\n0\nENDSEC\n0\nEOF\n")
STUBS = "delete window.showSaveFilePicker; window.__prints=0; window.print=()=>{window.__prints++};"

def cmd(pg, *lines):
    for l in lines:
        pg.fill('#cmdIn', l); pg.press('#cmdIn', 'Enter'); pg.wait_for_timeout(60)
def nents(pg): return pg.evaluate('S.ents.length')
def save_dl(pg, kind=None):
    pg.click('#bSave'); pg.wait_for_selector('#saveDlg:not([hidden])')
    if kind: pg.select_option('#svKind', kind)
    name = pg.input_value('#svName')
    with pg.expect_download(timeout=60000) as d: pg.click('#svOk')
    return name, d.value
def pdf_page(path):
    with pdfplumber.open(path) as pdf:
        p = pdf.pages[0]; segs = []
        for l in p.lines: segs.append((l['x0'], l['x1'], l['top'], l['bottom']))
        for c in p.curves:
            xs = [q[0] for q in c['pts']]; ys = [q[1] for q in c['pts']]; segs.append((min(xs), max(xs), min(ys), max(ys)))
        horiz = sorted([(x1 - x0) / MM for x0, x1, t, b in segs if abs(b - t) < 0.02], reverse=True)
        return round(p.width / MM, 2), round(p.height / MM, 2), horiz, len(pdf.pages)
def plot_pdf(pg, size, land, scale, name):
    pg.click('#bPlot'); pg.wait_for_selector('#plotDlg:not([hidden])')
    pg.select_option('#plSize', size); pg.select_option('#plLand', '1' if land else '0'); pg.select_option('#plScale', scale)
    with pg.expect_download(timeout=60000) as d: pg.click('#plPdf')
    f = OUT / name; d.value.save_as(f); return f

with sync_playwright() as p:
    br = p.chromium.launch(executable_path='/usr/bin/google-chrome', args=['--no-sandbox'])

    # ------------------------------------------------------------------ 1. free workflow
    G = '1 Free workflow'
    ctx = br.new_context(accept_downloads=True, viewport={'width': 1400, 'height': 860}); ctx.add_init_script(STUBS)
    pg = ctx.new_page(); reqs = []; errs = []; dialogs = []
    pg.on('request', lambda r: reqs.append(r.url)); pg.on('pageerror', lambda e: errs.append(str(e))); pg.on('dialog', lambda d: (dialogs.append(d.message), d.dismiss()))
    pg.goto(B + '/cad/')
    cards = pg.eval_on_selector_all('.edition', 'els=>els.map(e=>[e.querySelector("h2").innerText,e.querySelector(".price").innerText.replace(/\\s+/g," "),e.querySelector(".btn-title").innerText])')
    check('3 Product page', 'both editions shown together with the required labels', cards == [['UI-CAD Online', 'Free', 'Open online editor'], ['UI-CAD Pro', 'USD 10 per year per user, 12 months', 'Buy offline version']], cards)
    site = pg.content() + get('/') + get('/cad/about.html')
    check('3 Product page', 'no link offers the standalone application as a free download', 'ui-cad-offline' not in site and 'Download to use offline' not in site and urllib.request.urlopen(B + '/cad/app/').status == 200)
    try: urllib.request.urlopen(B + '/cad/download/ui-cad-offline.html'); gone = False
    except urllib.error.HTTPError as e: gone = e.code == 404
    check('3 Product page', 'the old free offline file is no longer served', gone)
    for path in ['/_pro/ui-cad-pro.dat', '/worker/index.js', '/worker/test-key.js', '/editions/public-key.json', '/wrangler.jsonc']:
        try: urllib.request.urlopen(B + path); code = 200
        except urllib.error.HTTPError as e: code = e.code
        check('3 Product page', 'not public: ' + path, code == 404, code)
    pg.click('#openEditor'); pg.wait_for_function('typeof S!=="undefined"&&typeof start==="function"')
    pg.set_input_files('#fileIn', str(DXF)); pg.wait_for_function('S.ents.length===3', timeout=30000)
    check(G, 'open a drawing (bracket.dxf, 3 objects)', nents(pg) == 3)
    cmd(pg, 'L', '0,0', '300,400', '')
    pg.keyboard.press('Escape')
    check(G, 'edit: add a line 0,0 to 300,400', nents(pg) == 4, nents(pg))
    name, dl = save_dl(pg); f = OUT / 'free-copy.dxf'; dl.save_as(f)
    check(G, 'save a copy: offered name and download', name == 'bracket-copy' and dl.suggested_filename == 'bracket-copy.dxf' and f.stat().st_size > 500, '%s -> %s, %d bytes' % (name, dl.suggested_filename, f.stat().st_size))
    with pg.expect_download() as d: pg.click('#bCsvP')
    csvp = OUT / 'free-points.csv'; d.value.save_as(csvp); rows = csvp.read_text().splitlines()
    check(G, 'export coordinates to CSV (points)', d.value.suggested_filename.endswith('.csv') and any(re.search(r'\b300\b.*\b400\b', r) for r in rows), '%s, %d rows' % (d.value.suggested_filename, len(rows)))
    with pg.expect_download() as d: pg.click('#bCsvE')
    csve = OUT / 'free-objects.csv'; d.value.save_as(csve)
    check(G, 'export objects to CSV', len(csve.read_text().splitlines()) == 5, csve.read_text().splitlines()[0][:60])
    pg.set_input_files('#fileIn', str(f)); pg.wait_for_function('S.ents.length===4&&S.file&&/free-copy/.test(S.file.name||S.name)', timeout=30000)
    check(G, 'the saved copy reopens with the added line', nents(pg) == 4)
    shown = pg.evaluate('document.body.innerText')
    pay_words = [w for w in ['Buy', 'USD', 'licence', 'Licence', 'Kaspi', 'payment', 'credit card'] if w in shown]
    check(G, 'no payment prompt, no licence prompt, no call to the order server', not pay_words and not [u for u in reqs if '/api/' in u or '/buy' in u or '/order' in u] and pg.query_selector('#licDlg') is None and '/cad/app/' in pg.url and not dialogs, 'words: %s' % pay_words)
    check(G, 'no script errors', not errs, errs)
    ctx.close()

    # ------------------------------------------------------------------ 2. purchase
    G = '2 Purchase and offline activation'
    ctx = br.new_context(accept_downloads=True, viewport={'width': 1200, 'height': 900}); pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    pg.goto(B + '/cad/'); pg.click('#buyPro'); pg.wait_for_url('**/cad/buy/'); pg.wait_for_function('document.getElementById("kzt").textContent.length>0')
    t = pg.inner_text('.shop')
    need = ['USD 10', '4,600 tenge', '12 months', 'A4 and A3', 'printing to scale', 'PDF export at the scale you set', 'UI-CAD-Pro.html', '.lic', 'Kaspi.kz']
    check('3 Product page', 'before checkout: price, licence term, Pro features and what is downloaded', all(n in t for n in need), [n for n in need if n not in t])
    pg.screenshot(path=str(OUT / 'shot-buy.png'), full_page=True)
    pg.click('#go'); pg.wait_for_timeout(600)
    check('3 Product page', 'empty form is refused with a clear message', 'Enter the name' in pg.inner_text('#msg'), pg.inner_text('#msg'))
    pg.fill('#name', 'Aigerim Sadykova'); pg.fill('#email', 'aigerim@example.com'); pg.click('#go'); pg.wait_for_url('**/cad/order/**'); pg.wait_for_selector('#num')
    num = pg.inner_text('#num'); order_url = pg.url
    check(G, 'order created, waiting for payment, no downloads yet', re.fullmatch(r'\d{8}', num) and 'waiting for payment' in pg.inner_text('#view').lower() and pg.query_selector('#dlApp') is None, num)
    pg.screenshot(path=str(OUT / 'shot-order-pending.png'), full_page=True)
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(order_url).query)); O = {'id': q['id'], 'token': q['t']}
    try: urllib.request.urlopen(B + '/api/orders/%s/app?t=%s' % (O['id'], O['token'])); pre = 200
    except urllib.error.HTTPError as e: pre = e.code
    check(G, 'files are refused before payment (HTTP 402)', pre == 402, pre)
    pg.click('#sim'); pg.wait_for_selector('#dlApp', timeout=20000)
    conf = pg.inner_text('#view').lower(); o = order(O)
    check(G, 'test purchase completed: confirmation shown', 'Payment received' in pg.inner_text('#title') and 'paid' in conf)
    check('3 Product page', 'after payment: receipt, download links and instructions', all(s.lower() in conf for s in ['Receipt', num, '4,600 tenge', o['licence_id'], 'Download UI-CAD-Pro.html', 'Download your licence', 'Add licence', 'Double-click', 'ROOLLER ENGINEERING', 'Licence period', 'Kaspi.kz, payment number']), [s for s in ['Receipt', num, '4,600 tenge', o['licence_id'], 'Download UI-CAD-Pro.html', 'Download your licence', 'Add licence', 'Double-click', 'ROOLLER ENGINEERING'] if s.lower() not in conf])
    pg.screenshot(path=str(OUT / 'shot-order-paid.png'), full_page=True)
    BUY = OUT / 'purchase'; BUY.mkdir(exist_ok=True)
    with pg.expect_download() as d: pg.click('#dlApp')
    app_name = d.value.suggested_filename; d.value.save_as(BUY / app_name)
    with pg.expect_download() as d: pg.click('#dlLic')
    lic_name = d.value.suggested_filename; d.value.save_as(BUY / lic_name)
    check(G, 'both files downloaded: UI-CAD-Pro.html and a .lic', app_name == 'UI-CAD-Pro.html' and lic_name.endswith('.lic') and (BUY / app_name).stat().st_size > 2e6, '%s (%.2f MB), %s' % (app_name, (BUY / app_name).stat().st_size / 1e6, lic_name))
    L1 = json.loads((BUY / lic_name).read_text())
    check('4 Licence', 'licence is personal and signed: name, email, number, dates, signature', L1['info']['name'] == 'Aigerim Sadykova' and L1['info']['email'] == 'aigerim@example.com' and L1['info']['expires'] == o['expires'] and len(L1['sig']) > 80, L1['info'])
    check(G, 'no script errors on the shop pages', not errs, errs)
    ctx.close()

    # ---- offline first launch (network disconnected before the application is opened)
    ctx = br.new_context(accept_downloads=True, offline=True, viewport={'width': 1400, 'height': 860}); ctx.add_init_script(STUBS)
    net = []; ctx.route('**/*', lambda r: r.continue_() if r.request.url.startswith(('file:', 'blob:', 'data:')) else (net.append(r.request.url), r.abort()))
    pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    PRO = 'file://' + str(BUY / app_name)
    pg.goto(PRO); pg.wait_for_function('window.UICAD_PRO&&document.getElementById("licChip").textContent.length>0')
    check(G, 'first launch offline: application opens and asks for the licence', pg.title() == 'UI-CAD Pro' and pg.evaluate('UICAD_PRO.state().state') == 'none' and pg.is_visible('#licDlg') and pg.is_visible('#bLic') and pg.inner_text('#bLic') == 'Add licence')
    pg.set_input_files('#licIn', str(BUY / lic_name)); pg.wait_for_function('UICAD_PRO.state().state==="valid"')
    chip = pg.inner_text('#licChip')
    check('4 Licence', '"Add licence" verifies the file locally and shows the expiry date', 'Licence valid until' in chip and str(int(o['expires'][8:])) in chip and o['expires'][:4] in chip and 'Aigerim Sadykova' in pg.inner_text('#licDlg'), chip)
    pg.click('#licClose'); pg.screenshot(path=str(OUT / 'shot-pro-licensed.png'))
    pg.click('#bNew'); pg.wait_for_function('S.ents.length===0')
    cmd(pg, 'L', '0,0', '1000,0', ''); pg.keyboard.press('Escape')
    check(G, 'edit offline: a 1 000 mm line is drawn', nents(pg) == 1 and abs(pg.evaluate('Math.hypot(S.ents[0].x2-S.ents[0].x1,S.ents[0].y2-S.ents[0].y1)') - 1000) < 1e-9)
    name, dl = save_dl(pg, 'dwg'); dwg = OUT / 'pro-line.dwg'; dl.save_as(dwg)
    head = dwg.read_bytes()[:6].decode('latin1')
    check(G, 'save offline: DWG written by the built-in converter', dl.suggested_filename.endswith('.dwg') and head.startswith('AC10') and dwg.stat().st_size > 5000, '%s, %s, %d bytes' % (dl.suggested_filename, head, dwg.stat().st_size))
    pg.set_input_files('#fileIn', str(dwg)); pg.wait_for_function('S.file&&/pro-line/.test(S.file.name||"")&&S.ents.length===1', timeout=60000)
    check(G, 'the saved DWG reopens offline with the 1 000 mm line', abs(pg.evaluate('Math.hypot(S.ents[0].x2-S.ents[0].x1,S.ents[0].y2-S.ents[0].y1)') - 1000) < 1e-6)

    # ------------------------------------------------------------------ 3. drawing scale
    G3 = '3 Drawing scale'
    f = plot_pdf(pg, 'A4', True, '10', 'scale-A4-landscape-1to10.pdf'); w, h, horiz, n = pdf_page(f)
    line_mm = min(horiz, key=lambda v: abs(v - 100)) if horiz else 0
    check(G, 'PDF export works offline', f.stat().st_size > 400 and n == 1, '%d bytes' % f.stat().st_size)
    check(G3, '1 000 mm line at 1:10 measures 100 mm on the PDF page', abs(line_mm - 100) < 0.01, 'measured %.4f mm' % line_mm)
    check(G3, 'A4 landscape page is 297 x 210 mm', (w, h) == (297.0, 210.0), '%s x %s' % (w, h))
    for size, land, exp in [('A4', False, (210.0, 297.0)), ('A3', True, (420.0, 297.0)), ('A3', False, (297.0, 420.0))]:
        f = plot_pdf(pg, size, land, '10', 'scale-%s-%s-1to10.pdf' % (size, 'landscape' if land else 'portrait')); w, h, horiz, n = pdf_page(f)
        lm = min(horiz, key=lambda v: abs(v - 100)) if horiz else 0
        check(G3, '%s %s page is %g x %g mm, line still 100 mm' % (size, 'landscape' if land else 'portrait', exp[0], exp[1]), (w, h) == exp and abs(lm - 100) < 0.01, '%s x %s, line %.4f mm' % (w, h, lm))
    f = plot_pdf(pg, 'A4', True, '5', 'scale-A4-landscape-1to5.pdf'); w, h, horiz, n = pdf_page(f)
    lm = min(horiz, key=lambda v: abs(v - 200)) if horiz else 0
    check(G3, 'another scale: the same line at 1:5 measures 200 mm', abs(lm - 200) < 0.01, 'measured %.4f mm' % lm)
    # a new sheet (layout) in A4 portrait with a viewport at 1:10
    n0 = pg.evaluate('S.layouts.length'); pg.click('#tabAdd'); pg.wait_for_function('S.space===%d&&S.layouts.length===%d' % (n0, n0 + 1))
    pg.select_option('#shSize', 'A4'); pg.wait_for_timeout(150); pg.select_option('#shLand', '0'); pg.wait_for_timeout(150)
    L = pg.evaluate('({pw:S.layouts[S.space].pw,ph:S.layouts[S.space].ph})')
    check(G3, 'sheet creation: new sheet set to A4 portrait', (L['pw'], L['ph']) == (210, 297), L)
    pg.evaluate('(()=>{const v=S.ents.find(e=>e.type==="viewport");S.sel=new Set([v.id]);renderProps();})()')
    pg.select_option('#props select[data-k="vs"]', '10'); pg.wait_for_timeout(200)
    pg.click('#bPlot'); pg.wait_for_selector('#plotDlg:not([hidden])')
    with pg.expect_download(timeout=60000) as d: pg.click('#plPdf')
    f = OUT / 'sheet-A4-portrait-1to10.pdf'; d.value.save_as(f); w, h, horiz, n = pdf_page(f)
    lm = min(horiz, key=lambda v: abs(v - 100)) if horiz else 0
    check(G3, 'sheet with a viewport at 1:10: page 210 x 297 mm, line 100 mm', (w, h) == (210.0, 297.0) and abs(lm - 100) < 0.01, '%s x %s, line %.4f mm' % (w, h, lm))
    pg.evaluate('S.sel.clear();renderProps()'); pg.select_option('#shSize', 'A3'); pg.wait_for_timeout(150); pg.select_option('#shLand', '1'); pg.wait_for_timeout(150)
    pg.click('#bPlot'); pg.wait_for_selector('#plotDlg:not([hidden])')
    with pg.expect_download(timeout=60000) as d: pg.click('#plPdf')
    f = OUT / 'sheet-A3-landscape-1to10.pdf'; d.value.save_as(f); w, h, horiz, n = pdf_page(f)
    lm = min(horiz, key=lambda v: abs(v - 100)) if horiz else 0
    check(G3, 'the same sheet changed to A3 landscape: page 420 x 297 mm, line 100 mm', (w, h) == (420.0, 297.0) and abs(lm - 100) < 0.01, '%s x %s, line %.4f mm' % (w, h, lm))
    # print (the browser print dialog is replaced by a counter)
    pg.click('#bPlot'); pg.wait_for_selector('#plotDlg:not([hidden])'); pg.click('#plPrint'); pg.wait_for_function('window.__prints===1', timeout=30000)
    css = pg.evaluate('document.getElementById("printCss").textContent'); info = pg.evaluate('S.printInfo'); iw = pg.evaluate('document.getElementById("printImg").naturalWidth')
    check(G, 'printing works offline: print dialog called with the sheet size', '@page{size:420.00mm 297.00mm' in css and 'width:420.00mm' in css and iw == info['w'] and abs(info['w'] / info['dpi'] * 25.4 - 420) < 0.5, 'page rule 420.00mm x 297.00mm, picture %d px at %d dpi' % (info['w'], info['dpi']))
    check(G, 'no network request was attempted by UI-CAD Pro', not net, net[:3])
    check(G, 'no script errors in UI-CAD Pro', not errs, errs)

    # ------------------------------------------------------------------ 4. licence: renewal in the same copy, expiry
    G4 = '4 Payment and licence handling'
    R = new_order('Aigerim Sadykova', 'aigerim@example.com', o['licence_id']); api('/api/test/pay', {'id': R['id'], 't': R['token']}); r2 = order(R)
    exp1, exp2 = o['expires'], r2['expires']
    check(G4, 'renewal bought early continues from the end of the current licence (+12 months)', r2['status'] == 'paid' and exp2 == '%d%s' % (int(exp1[:4]) + 1, exp1[4:]) and r2['licence_id'] != o['licence_id'], '%s -> %s' % (exp1, exp2))
    (OUT / 'renewal.lic').write_text(lic_of(R))
    pg.set_input_files('#licIn', str(OUT / 'renewal.lic')); pg.wait_for_function('UICAD_PRO.state().info.expires==="%s"' % exp2)
    check(G4, 'renewal without reinstalling: new .lic loaded into the running copy, new date shown', exp2[:4] in pg.inner_text('#licChip') and pg.evaluate('S.layouts.length') == n0 + 1, pg.inner_text('#licChip'))
    pg.reload(); pg.wait_for_function('window.UICAD_PRO&&UICAD_PRO.state().state==="valid"')
    check(G4, 'the renewed licence is kept after the application is closed and opened again', pg.evaluate('UICAD_PRO.state().info.expires') == exp2 and not pg.is_visible('#licDlg'))
    # tampered and foreign licences
    bad = json.loads(json.dumps(L1)); import base64
    inf = dict(bad['info']); inf['expires'] = '2099-01-01'; bad['payload'] = base64.urlsafe_b64encode(json.dumps(inf).encode()).decode().rstrip('='); bad['info'] = inf
    (OUT / 'tampered.lic').write_text(json.dumps(bad))
    pg.set_input_files('#licIn', str(OUT / 'tampered.lic')); pg.wait_for_timeout(500)
    check('4 Licence', 'a licence with a changed expiry date is rejected (signature check)', pg.evaluate('UICAD_PRO.state().info.expires') == exp2 and 'signature' in pg.inner_text('#licNote'), pg.inner_text('#licNote')[:70])
    (OUT / 'notalicence.lic').write_text('hello')
    pg.set_input_files('#licIn', str(OUT / 'notalicence.lic')); pg.wait_for_timeout(300)
    check('4 Licence', 'a file that is not a licence is rejected with a clear message', 'not a UI-CAD Pro licence' in pg.inner_text('#licNote'))
    ctx.close()

    # expired licence: a licence that ends today, then the date moves on
    ctx = br.new_context(accept_downloads=True, offline=True, viewport={'width': 1400, 'height': 860}); ctx.add_init_script(STUBS)
    pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    today = pg.evaluate('(()=>{const d=new Date(),p=n=>String(n).padStart(2,"0");return d.getFullYear()+"-"+p(d.getMonth()+1)+"-"+p(d.getDate())})()')
    (OUT / 'ends-today.lic').write_text(node_lic(today, 'Aigerim Sadykova', 'UC-ENDSTODAY1'))
    pg.goto(PRO); pg.wait_for_function('window.UICAD_PRO'); pg.set_input_files('#licIn', str(OUT / 'ends-today.lic')); pg.wait_for_function('UICAD_PRO.state().state==="valid"')
    check(G4, 'a licence is valid through its last day, with a reminder', '0 days left' in pg.inner_text('#licChip') or 'days left' in pg.inner_text('#licChip'), pg.inner_text('#licChip'))
    pg.click('#licClose'); pg.set_input_files('#fileIn', str(DXF)); pg.wait_for_function('S.ents.length===3', timeout=30000)
    cmd(pg, 'L', '0,0', '50,50', ''); pg.keyboard.press('Escape'); before = nents(pg)
    pg.wait_for_timeout(11500)   # the 10-second recovery copy
    pg.evaluate('localStorage.setItem("uicad.pro.seen",String(Date.now()+3*864e5))')                               # three days later
    pg.reload(); pg.wait_for_function('window.UICAD_PRO&&UICAD_PRO.state().state!=="none"'); pg.wait_for_timeout(800)
    stt = pg.evaluate('UICAD_PRO.state().state'); dlg = pg.inner_text('#licDlg')
    check(G4, 'expired licence: detected, with the expiry date and how to renew', stt == 'expired' and 'Licence expired' in pg.inner_text('#licChip') and 'Your drawings are safe' in dlg and 'uiproject.kz/cad/buy/' in dlg and 'Add licence' in dlg, pg.inner_text('#licChip'))
    check(G4, 'expired licence: the drawing in progress is still there', nents(pg) == before == 4, '%d objects' % nents(pg))
    pg.screenshot(path=str(OUT / 'shot-pro-expired.png'))
    lay0 = pg.evaluate('S.layouts.length'); pg.click('#licClose'); cmd(pg, 'L', '0,0', '9,9', ''); pg.keyboard.press('Escape')
    blocked_tool = nents(pg) == before
    pg.evaluate('S.sel=new Set([S.ents[0].id]);'); pg.keyboard.press('Delete'); pg.wait_for_timeout(200)
    blocked_del = nents(pg) == before
    pg.click('#licClose') if pg.is_visible('#licDlg') else None
    pg.click('#bPlot'); pg.wait_for_timeout(300); blocked_plot = not pg.is_visible('#plotDlg')
    pg.click('#licClose') if pg.is_visible('#licDlg') else None
    pg.click('#tabAdd'); pg.wait_for_timeout(300); blocked_sheet = pg.evaluate('S.layouts.length') == lay0
    check(G4, 'expired licence: drawing, erasing, sheets and PDF / Print are switched off', blocked_tool and blocked_del and blocked_plot and blocked_sheet, [blocked_tool, blocked_del, blocked_plot, blocked_sheet])
    pg.click('#licClose') if pg.is_visible('#licDlg') else None
    name, dl = save_dl(pg); kept = OUT / 'expired-kept.dxf'; dl.save_as(kept)
    with pg.expect_download() as d: pg.click('#bCsvP')
    check(G4, 'expired licence: the user can still open, save and export the drawing', kept.stat().st_size > 500 and d.value.suggested_filename.endswith('.csv'), '%s, %d bytes' % (dl.suggested_filename, kept.stat().st_size))
    pg.set_input_files('#licIn', str(OUT / 'renewal.lic')); pg.wait_for_function('UICAD_PRO.state().state==="valid"'); pg.click('#licClose')
    cmd(pg, 'L', '0,0', '9,9', ''); pg.keyboard.press('Escape')
    check(G4, 'renewal after expiry: the new .lic unlocks the same copy, the drawing is unchanged plus the new line', nents(pg) == before + 1, pg.inner_text('#licChip'))
    check(G4, 'no script errors', not errs, errs)
    ctx.close()

    # ------------------------------------------------------------------ 4. cancelled and interrupted checkout
    ctx = br.new_context(accept_downloads=True, viewport={'width': 1200, 'height': 900}); pg = ctx.new_page()
    pg.goto(B + '/cad/buy/'); pg.fill('#name', 'Bolat Cancel'); pg.fill('#email', 'bolat@example.com'); pg.click('#go'); pg.wait_for_selector('#num'); num = pg.inner_text('#num'); url_c = pg.url
    pg.goto(B + '/cad/'); pg.wait_for_selector('#resume:not([hidden])')
    check(G4, 'interrupted checkout: the product page offers the way back to the order', num in pg.inner_text('#resume') and 'Return to the order' in pg.inner_text('#resume'), pg.inner_text('#resume')[:80])
    pg.click('#resume a'); pg.wait_for_selector('#num')
    check(G4, 'interrupted checkout: the order page opens again, still waiting, same number', pg.inner_text('#num') == num and pg.url == url_c)
    pg.click('#cancel'); pg.click('#cancel'); pg.wait_for_function('document.getElementById("title").innerText.includes("closed")')
    txt = pg.inner_text('#view')
    check(G4, 'cancelled checkout: clear message, nothing charged, button to start again', 'nothing was charged' in txt.lower() and 'start a new order' in txt.lower() and 'open the online editor' in txt.lower(), '')
    pg.screenshot(path=str(OUT / 'shot-order-cancelled.png'), full_page=True)
    kc = json.loads(kaspi(command='check', txn_id=next_txn(), account=num, sum='0.00')); kp = json.loads(kaspi(command='pay', txn_id=next_txn(), account=num, sum='4600.00', txn_date='20261206120000'))
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url_c).query)); C = {'id': q['id'], 'token': q['t']}
    check(G4, 'cancelled order cannot be paid: Kaspi is told "order cancelled" (result 2), no licence issued', kc['result'] == 2 and kp['result'] == 2 and order(C)['status'] == 'cancelled' and api('/api/orders/%s/licence?t=%s' % (C['id'], C['token']))[0] == 402, [kc['result'], kp['result']])
    pg.goto(B + '/cad/'); check(G4, 'after cancelling, the reminder is gone', pg.is_hidden('#resume'))
    pg.click('#buyPro'); pg.fill('#name', 'Bolat Cancel'); pg.fill('#email', 'bolat@example.com'); pg.click('#go'); pg.wait_for_selector('#num')
    num2 = pg.inner_text('#num'); pg.click('#sim'); pg.wait_for_selector('#dlApp', timeout=20000)
    check(G4, 'the customer returns and completes a new purchase', num2 != num and 'Payment received' in pg.inner_text('#title'))
    pg.goto(B + '/cad/order/?id=00000000-0000-0000-0000-000000000000&t=x'); pg.wait_for_function('document.getElementById("title").innerText.includes("not found")')
    check(G4, 'a wrong or incomplete order link gives a clear message and a way to start again', 'start a new order' in pg.inner_text('#view'))
    ctx.close()

    # ------------------------------------------------------------------ 5. bank card (Halyk ePay, played by tests/mock_epay.py)
    G5 = '5 Card payment'
    MOCK = 'http://127.0.0.1:9911'
    def mock(path, body): 
        req = urllib.request.Request(MOCK + path, data=json.dumps(body).encode()); return json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
    ctx = br.new_context(accept_downloads=True, viewport={'width': 1200, 'height': 900}); pg = ctx.new_page(); errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    def start_order(name):
        pg.goto(B + '/cad/buy/'); pg.wait_for_function('document.getElementById("payHow").textContent.includes("card")')
        pg.fill('#name', name); pg.fill('#email', 'card@example.com'); pg.click('#go'); pg.wait_for_selector('#num')
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(pg.url).query)); return pg.inner_text('#num'), {'id': q['id'], 'token': q['t']}
    pg.goto(B + '/cad/buy/'); pg.wait_for_function('document.getElementById("payHow").textContent.includes("card")')
    check(G5, 'checkout page names both ways to pay', 'Visa or Mastercard from any country' in pg.inner_text('#payHow') and 'Kaspi.kz' in pg.inner_text('#payHow'), pg.inner_text('#payHow'))
    num, O1 = start_order('John Carter')
    check(G5, 'order page offers "Pay by card" beside Kaspi', pg.is_visible('#card') and 'Halyk Bank' in pg.inner_text('#view') and 'Kaspi.kz' in pg.inner_text('#view'))
    pg.screenshot(path=str(OUT / 'shot-order-pending-card.png'), full_page=True)
    pg.click('#card'); pg.wait_for_selector('#mockBank'); bank = pg.inner_text('#mockBank')
    check(G5, 'the bank page receives the invoice (order number + attempt), amount in tenge and description', (num + '01') in bank and '4600 KZT' in bank and 'UI-CAD Pro' in bank, bank.replace('\n', ' ')[:110])
    pg.click('#mockNo'); pg.wait_for_function('document.body.innerText.includes("not completed")&&!document.getElementById("mockBank")')
    check(G5, 'declined card: the customer is told nothing was charged and can try again', 'not completed' in pg.inner_text('#view') and order(O1)['status'] == 'pending' and 'card=' not in pg.url)
    pg.click('#card'); pg.wait_for_selector('#mockBank')
    check(G5, 'a new attempt gets a new invoice number', (num + '02') in pg.inner_text('#mockBank'))
    pg.click('#mockOk'); pg.wait_for_selector('#dlApp', timeout=30000); o1 = order(O1); conf = pg.inner_text('#view')
    check(G5, 'card payment confirmed by the bank notification: order paid, licence issued, receipt says bank card', o1['status'] == 'paid' and o1['pay_method'] == 'card' and o1['pay_ref'] == num + '02' and 'Bank card' in conf and (num + '02') in conf, '%s %s' % (o1['pay_method'], o1['pay_ref']))
    pg.screenshot(path=str(OUT / 'shot-order-paid-card.png'), full_page=True)
    lic1 = lic_of(O1); r = mock('/mock/repeat', {'invoiceId': num + '02'})
    check(G5, 'the same bank notification again: same licence, no second one', r['postlink'] == 200 and lic_of(O1) == lic1 and json.loads(lic1)['info']['name'] == 'John Carter', r['body'])
    k = json.loads(kaspi(command='check', txn_id=next_txn(), account=num, sum='0.00'))
    check(G5, 'an order paid by card cannot be paid again through Kaspi (result 3)', k['result'] == 3)
    num, O2 = start_order('Lost Notice'); pg.click('#card'); pg.wait_for_selector('#mockBank'); pg.click('#mockLost'); pg.wait_for_selector('#dlApp', timeout=40000)
    check(G5, 'bank notification lost: the order page asks the bank itself and still delivers', order(O2)['status'] == 'paid' and order(O2)['pay_ref'] == num + '01')
    num, O3 = start_order('Forged Notice'); pg.click('#card'); pg.wait_for_selector('#mockBank')
    f = mock('/mock/forge', {'invoiceId': num + '01'})
    check(G5, 'a notification without the invoice secret is refused (HTTP 403) and nothing is issued', f['postlink'] == 403 and order(O3)['status'] == 'pending' and api('/api/orders/%s/licence?t=%s' % (O3['id'], O3['token']))[0] == 402, f)
    s, d = api('/api/epay/postlink', {'invoiceId': '0000000001', 'code': 'ok', 'amount': 4600, 'secret_hash': 'x'})
    check(G5, 'a notification for an unknown invoice is refused', s == 403)
    check(G5, 'no script errors', not errs, errs)
    ctx.close()
    br.close()

# ------------------------------------------------------------------ 4. Kaspi confirmations (server)
G4 = '4 Payment and licence handling'
D = new_order('Dana Duplicate', 'dana@example.com'); acc = order(D)['number']
c = json.loads(kaspi(command='check', txn_id=next_txn(), account=acc, sum='0.00'))
check(G4, 'Kaspi check: order found, amount returned', c['result'] == 0 and '"sum":4600.00' in kaspi(command='check', txn_id=next_txn(), account=acc, sum='0.00'), c)
check(G4, 'Kaspi check: unknown order number gives "not found" (result 1)', json.loads(kaspi(command='check', txn_id=next_txn(), account='11111111', sum='0.00'))['result'] == 1)
w = json.loads(kaspi(command='pay', txn_id=next_txn(), account=acc, sum='100.00', txn_date='20261206120000'))
check(G4, 'a payment of the wrong amount is refused and no licence is issued', w['result'] == 5 and order(D)['status'] == 'pending', w)
check(G4, 'the licence is issued only after the server has the payment', api('/api/orders/%s/licence?t=%s' % (D['id'], D['token']))[0] == 402)
t1 = next_txn(); args = dict(command='pay', txn_id=t1, account=acc, sum='4600.00', txn_date='20261206120500')
with concurrent.futures.ThreadPoolExecutor(6) as ex: first = list(ex.map(lambda _: kaspi(**args), range(6)))
lic_a = lic_of(D); again = [kaspi(**args) for _ in range(3)]; lic_b = lic_of(D)
bodies = set(first + again); ok_body = json.loads(first[0])
check(G4, 'duplicate payment confirmation (same txn_id, 6 at once and 3 later): one identical answer every time', len(bodies) == 1 and ok_body['result'] == 0 and ok_body['txn_id'] == t1 and 'prv_txn_id' in ok_body, sorted(bodies)[0])
check(G4, 'duplicate confirmation returns the existing licence: the file is byte-for-byte the same', lic_a == lic_b and order(D)['kaspi_txn_id'] == t1 and json.loads(lic_a)['info']['id'] == order(D)['licence_id'], order(D)['licence_id'])
other = json.loads(kaspi(command='pay', txn_id=next_txn(), account=acc, sum='4600.00', txn_date='20261206120900'))
check(G4, 'a second payment attempt for a paid order is refused as "already paid" (result 3)', other['result'] == 3 and lic_of(D) == lic_a, other)
s, d = api('/api/orders/%s/cancel?t=%s' % (D['id'], D['token']), method='POST')
check(G4, 'a paid order cannot be cancelled', s == 409)
check(G4, 'order details need the secret link', api('/api/orders/%s?t=wrong' % D['id'])[0] == 404)
s, d = api('/api/orders', {'name': 'X', 'email': 'nope'}); check(G4, 'bad order details are refused', s == 400, d.get('error'))
s, d = api('/api/orders', {'name': 'Renew Wrong', 'email': 'a@b.kz', 'renew': 'UC-AAAAAAAAAA'}); check(G4, 'renewal with an unknown licence number is refused with an explanation', s == 400 and 'No licence with this number' in d.get('error', ''), d.get('error'))

(OUT / 'acceptance.json').write_text(json.dumps(results, indent=1, ensure_ascii=False))
bad = [r for r in results if not r['pass']]
print('\n%d checks, %d passed, %d failed' % (len(results), len(results) - len(bad), len(bad)))
sys.exit(1 if bad else 0)
