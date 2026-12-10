#!/usr/bin/env python3
"""UI-CAD Online with every feature, free, online only (tools/patch_online_all_features.py, 10 Dec 2026).

    python3 tests/free_all_features_test.py [CHROME_PATH]

Starts its own static server on 127.0.0.1:8792 and acts as a new visitor in a fresh browser profile with internet:
opens a DXF (written by ezdxf, with a sheet) and a DWG (written by the editor), edits each, saves a copy and reopens
it, makes a sheet with viewports and a title block, saves a PDF at true scale, prints, and saves and reopens the
sheet in DWG. No payment, subscription, licence or account prompt may appear, and the editor may ask no other host
for anything. Then checks that the editor cannot be used offline: no service worker, no web app manifest, no
download, and a visitor without a connection gets no editor.

Needs Python Playwright, Chrome (default /usr/bin/google-chrome), ezdxf and pdfplumber. Saves go to browser
downloads (S.noPicker=true, the path every browser without the system save dialog takes); window.print is replaced
by a counter, so no real print dialog opens.
"""
import functools, http.server, io, pathlib, socketserver, subprocess, sys, tempfile, threading
import ezdxf, pdfplumber
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = 8792
BASE = f'http://127.0.0.1:{PORT}'
URL = BASE + '/cad/app/'
CHROME = sys.argv[1] if len(sys.argv) > 1 else '/usr/bin/google-chrome'
TMP = pathlib.Path(tempfile.mkdtemp(prefix='uicad-free-'))
results = []


def check(name, ok, detail=''):
    results.append(bool(ok))
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <- ' + str(detail)[:400]), flush=True)


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


socketserver.ThreadingTCPServer.allow_reuse_address = True
srv = socketserver.ThreadingTCPServer(('127.0.0.1', PORT), functools.partial(Quiet, directory=str(ROOT)))
threading.Thread(target=srv.serve_forever, daemon=True).start()

# ---- a DXF from outside the editor: lines, a circle, two layers, a dimension and one paper-space sheet
doc = ezdxf.new('R2013', setup=True)
doc.units = ezdxf.units.MM
doc.layers.add('HULL', color=1); doc.layers.add('STIFF', color=3)
msp = doc.modelspace()
msp.add_lwpolyline([(0, 0), (8000, 0), (8000, 3000), (0, 3000)], close=True, dxfattribs={'layer': 'HULL'})
for x in range(1000, 8000, 1000):
    msp.add_line((x, 0), (x, 400), dxfattribs={'layer': 'STIFF'})
msp.add_circle((4000, 1500), 300, dxfattribs={'layer': 'HULL'})
msp.add_text('OUTSIDE DXF', dxfattribs={'height': 150}).set_placement((200, 2600))
msp.add_linear_dim(base=(0, -600), p1=(0, 0), p2=(8000, 0)).render()
lay = doc.layouts.new('Sheet A')
lay.page_setup(size=(420, 297), margins=(10, 10, 10, 10), units='mm')
lay.add_viewport(center=(210, 148.5), size=(380, 250), view_center_point=(4000, 1500), view_height=5000)
dxf_path = TMP / 'outside.dxf'
doc.saveas(dxf_path)
DXF = dxf_path.read_bytes()

NEW_USER_TEXT = ['licence key', 'license key', 'subscription', 'subscribe', 'buy pro', 'upgrade to pro', 'payment', 'pay now',
                 'trial', 'sign in', 'sign up', 'log in', 'activate', 'not part of ui-cad online', 'later pro']
external, paid = [], []


def watch(page):
    def on_req(r):
        u = r.url
        if not (u.startswith(BASE) or u.startswith('data:') or u.startswith('blob:')):
            external.append(u)
        if any(k in u for k in ('/api/orders', '/_pro/', '.lic', 'kaspi', 'epay', 'licen')):
            paid.append(u)
    page.on('request', on_req)


def ready(p):
    p.wait_for_function('typeof buildFile==="function"&&typeof hist!=="undefined"&&hist.length>0', timeout=60000)
    p.evaluate('S.noPicker=true')


def cmd(p, s):
    if s:
        p.fill('#cmdIn', s)
    p.press('#cmdIn', 'Enter')


def save(p, kind, name):
    p.click('#bSaveAs'); p.wait_for_selector('#saveDlg:not([hidden])')
    p.select_option('#svKind', kind); p.fill('#svName', name)
    with p.expect_download(timeout=120000) as dl:
        p.click('#svOk')
    d = dl.value; f = TMP / d.suggested_filename; d.save_as(f); p.wait_for_function('!busy')
    return f


def open_file(p, path_or_bytes, name):
    n = p.evaluate('$("log").children.length')
    data = path_or_bytes if isinstance(path_or_bytes, bytes) else pathlib.Path(path_or_bytes).read_bytes()
    p.set_input_files('#fileIn', files=[{'name': name, 'mimeType': 'application/octet-stream', 'buffer': data}])
    p.wait_for_function('n => [...$("log").children].slice(n).some(d => /^(Opened|Could not)/.test(d.textContent))', arg=n, timeout=60000)
    p.wait_for_function('!busy')
    return p.evaluate('n => [...$("log").children].slice(n).map(d => d.textContent).join(" | ")', n)


def tabs(p):
    return p.evaluate('[...document.querySelectorAll("#tabs .tab")].map(b=>b.textContent)')


with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path=CHROME, args=['--no-sandbox'])

    # A DWG to open, written by the editor in a separate profile (no DWG writer outside it is available here)
    c0 = b.new_context(); p0 = c0.new_page(); p0.goto(URL); ready(p0)
    DWG = bytes(p0.evaluate('async()=>{ $("cadVer").value="2013"; return Array.from(await buildFile("dwg")); }'))
    c0.close()
    check('test files: a DXF written by ezdxf and a DWG 2013 written by the editor', DXF[:20].strip().startswith(b'0') and DWG[:6] == b'AC1027', DWG[:6])

    # ================= a new visitor with internet =================
    ctx = b.new_context(viewport={'width': 1500, 'height': 900}, accept_downloads=True)
    p = ctx.new_page(); watch(p)
    errs = []; p.on('pageerror', lambda e: errs.append(str(e)))
    p.goto(BASE + '/cad/')
    p.click('a[href="app/"]', timeout=10000) if p.locator('a[href="app/"]').count() else p.goto(URL)
    p.wait_for_url('**/cad/app/**'); ready(p)
    body = p.inner_text('body').lower()
    check('A1 the editor opens straight away from the product page, nothing asked first', p.evaluate('S.ents.length>=0&&$("saveDlg").hidden'))
    check('A2 the top bar still says UI-CAD Online', p.inner_text('.brand').replace('\n', '').replace(' ', '') == 'UI-CADOnline', p.inner_text('.brand'))
    check('A3 no payment, subscription, licence, trial or sign-in wording anywhere in the editor',
          not [w for w in NEW_USER_TEXT if w in body], [w for w in NEW_USER_TEXT if w in body])
    check('A4 every feature is there: PDF / Print button, + Layout tab, viewport, title block and plot tools',
          p.evaluate('!!$("bPlot")&&!!$("plotDlg")&&!!$("printBox")&&!!TOOLS.mview&&!!TOOLS.titleblk&&!!TOOLS.plot&&typeof plotPdf==="function"&&typeof plotPrint==="function"&&typeof addLayout==="function"&&!FREE'))
    p.wait_for_selector('#bFeedback, button:has-text("Send feedback")', timeout=15000)
    check('A5 the Send feedback button is still beside Help',
          p.evaluate('(()=>{const h=$("bHelp");const n=h&&h.nextElementSibling;return !!n&&/send feedback/i.test(n.textContent)})()'))
    check('A6 nothing about a licence or order is stored in the browser',
          p.evaluate('Object.keys(localStorage).filter(k=>/pro|licen|order/i.test(k)).length===0'), p.evaluate('Object.keys(localStorage)'))

    # ---- B. DXF from outside: open, edit, save a copy, reopen
    t = open_file(p, DXF, 'outside.dxf')
    check('B1 the DXF from outside opens', 'Opened outside.dxf' in t, t)
    check('B2 its sheet comes in as a tab', 'Sheet A' in tabs(p), tabs(p))
    p.click('#tabs .tab[data-i="-1"]'); p.wait_for_timeout(150)
    n0 = p.evaluate('modelEnts().length')
    for s in ['L', '0,4000', '8000,4000', '']:
        cmd(p, s)
    check('B3 a line is drawn in it', p.evaluate('modelEnts().length') == n0 + 1)
    f = save(p, 'dxf:2013', 'outside-copy')
    check('B4 Save as writes outside-copy.dxf', f.name == 'outside-copy.dxf' and f.stat().st_size > 1000, f)
    rd = ezdxf.readfile(f)
    check('B5 ezdxf reads the saved copy: the new line, the 7 stiffeners and the sheet are in it',
          any(abs(e.dxf.start.y - 4000) < 1e-6 and abs(e.dxf.end.x - 8000) < 1e-6 for e in rd.modelspace().query('LINE'))
          and len(rd.modelspace().query('LINE[layer=="STIFF"]')) == 7 and 'Sheet A' in rd.layouts.names(), rd.layouts.names())
    t = open_file(p, f, 'outside-copy.dxf')
    check('B6 the copy reopens in the editor with the line', 'Opened outside-copy.dxf' in t and p.evaluate('modelEnts().length') == n0 + 1, t)

    # ---- C. DWG: open, edit, save a copy, reopen
    t = open_file(p, DWG, 'plan.dwg')
    check('C1 the DWG opens', 'Opened plan.dwg' in t, t)
    n1 = p.evaluate('modelEnts().length')
    for s in ['C', '0,0', '500', '']:
        cmd(p, s)
    check('C2 a circle is drawn in it', p.evaluate('modelEnts().length') == n1 + 1)
    f = save(p, 'dwg:2013', 'plan-copy')
    check('C3 Save as writes plan-copy.dwg (DWG 2013)', f.name == 'plan-copy.dwg' and f.read_bytes()[:6] == b'AC1027', f)
    t = open_file(p, f, 'plan-copy.dwg')
    check('C4 the copy reopens with the circle', 'Opened plan-copy.dwg' in t and p.evaluate('modelEnts().length') == n1 + 1, t)

    # ---- D. sheets: a new sheet with viewports and a title block
    before = tabs(p)
    p.click('#tabAdd'); p.wait_for_timeout(500)
    check('D1 + Layout makes a new sheet and shows it', len(tabs(p)) == len(before) + 1 and p.evaluate('S.space') >= 0, tabs(p))
    check('D2 the new sheet is A3 landscape with one viewport onto the model',
          p.evaluate('[curLayout().pw,curLayout().ph,S.ents.filter(e=>e.type==="viewport").length]') == [420, 297, 1])
    p.select_option('#shSize', 'A2'); p.wait_for_timeout(80)
    check('D3 sheet size can be changed (A2)', p.evaluate('[curLayout().pw,curLayout().ph]') == [594, 420])
    p.select_option('#shSize', 'A3'); p.wait_for_timeout(80)
    p.evaluate('S.osnap=false')
    box = p.locator('#cv').bounding_box()
    def w2s(x, y):
        q = p.evaluate(f'(()=>{{const s=w2s(P({x},{y}));return [s.x,s.y]}})()'); return box['x'] + q[0], box['y'] + q[1]
    p.evaluate('fitPaper()'); p.wait_for_timeout(100)
    cmd(p, 'MV'); a = w2s(300, 200); p.mouse.click(*a); a = w2s(400, 280); p.mouse.move(*a); p.mouse.click(*a); p.wait_for_timeout(200)
    check('D4 MV adds a second viewport', p.evaluate('S.ents.filter(e=>e.type==="viewport").length') == 2)
    p.keyboard.press('Escape'); cmd(p, 'TB'); p.wait_for_timeout(150)
    check('D5 TB adds a title block', p.evaluate('S.ents.filter(e=>e.type==="text").length') >= 10)
    sheet_name = p.evaluate('curLayout().name')

    # ---- E. PDF at true scale
    p.keyboard.press('Escape'); p.mouse.move(700, 450); p.keyboard.press('Control+p'); p.wait_for_timeout(200)
    check('E1 Ctrl+P opens PDF / Print for the sheet', p.evaluate('!$("plotDlg").hidden') and 'A3 landscape' in p.evaluate('$("plInfo").textContent'), p.evaluate('$("plInfo").textContent'))
    with p.expect_download(timeout=120000) as dl:
        p.click('#plPdf')
    d = dl.value; pdf = TMP / d.suggested_filename; d.save_as(pdf)
    with pdfplumber.open(pdf) as P:
        pg0 = P.pages[0]; w, h = pg0.width * 25.4 / 72, pg0.height * 25.4 / 72
    check('E2 the PDF is saved and its page is A3 landscape (420 x 297 mm)', pdf.suffix == '.pdf' and abs(w - 420) < 0.5 and abs(h - 297) < 0.5, (pdf.name, w, h))
    # true scale: a 1000 mm model line in a 1:10 viewport measures 100 mm on paper
    p.click('#bNew'); p.wait_for_timeout(200)
    for s in ['L', '0,0', '1000,0', '']:
        cmd(p, s)
    p.click('#tabAdd'); p.wait_for_timeout(400)
    p.evaluate('(()=>{const v=S.ents.find(e=>e.type==="viewport");S.sel.clear();S.sel.add(v.id);renderProps()})()'); p.wait_for_timeout(100)
    p.select_option('#props [data-k=vs]', '10'); p.wait_for_timeout(100)
    p.keyboard.press('Escape'); p.mouse.move(700, 450); p.keyboard.press('Control+p'); p.wait_for_timeout(200)
    with p.expect_download(timeout=120000) as dl:
        p.click('#plPdf')
    d = dl.value; pdf2 = TMP / ('scale-' + d.suggested_filename); d.save_as(pdf2)
    with pdfplumber.open(pdf2) as P:
        lens = sorted((ln['x1'] - ln['x0']) * 25.4 / 72 for ln in P.pages[0].lines if abs(ln['y1'] - ln['y0']) < 0.01)
    check('E3 true scale: a 1000 mm line in a 1:10 viewport is 100.00 mm long in the PDF', any(abs(x - 100) < 0.05 for x in lens), lens[-6:])

    # ---- F. print
    p.evaluate('window.__printed=0;window.print=()=>{window.__printed++}')
    p.keyboard.press('Control+p'); p.wait_for_timeout(150)
    p.evaluate('S.printInfo=null'); p.click('#plPrint')
    p.wait_for_function('window.__printed>0&&S.printInfo', timeout=60000)
    info = p.evaluate('({css:$("printCss").textContent.slice(0,60),src:$("printImg").src.slice(0,5),nw:$("printImg").naturalWidth,i:S.printInfo})')
    check('F1 Print renders the sheet at 300 dpi and opens the browser print dialog',
          info['css'].startswith('@page{size:420.00mm 297.00mm') and info['src'] == 'blob:' and info['nw'] == info['i']['w'] and info['i']['dpi'] == 300, info)

    # ---- G. the sheet is saved in DWG and comes back
    f = save(p, 'dwg:2013', 'with-sheet')
    t = open_file(p, f, 'with-sheet.dwg')
    check('G1 a DWG saved with the new sheet reopens with the sheet and its viewport', 'Opened with-sheet.dwg' in t and 'Layout1' in tabs(p), tabs(p))
    f = save(p, 'draftline', 'with-sheet')
    t = open_file(p, f, 'with-sheet.draftline')
    check('G2 the UI-CAD file keeps the sheet too', 'Layout1' in tabs(p), tabs(p))

    check('H1 the editor asked no other host for anything (no payment, licence or tracking request)', not external, external[:5])
    check('H2 no order, licence or Pro address was called', not paid, paid)
    check('H3 no script errors', not errs, errs[:3])
    regs = p.evaluate('navigator.serviceWorker?navigator.serviceWorker.getRegistrations().then(r=>r.length):0')
    check('I1 no service worker is registered (no offline mode)', regs == 0, regs)
    check('I2 no web app manifest is linked', p.evaluate('!document.querySelector("link[rel=manifest]")'))
    ctx.set_offline(True)
    try:
        p.reload(timeout=15000); offline_ok = p.evaluate('typeof buildFile==="function"')
    except Exception:
        offline_ok = False
    check('I3 the same visitor reloading without a connection gets no editor', not offline_ok)
    ctx.close()

    # ---- a visitor without any connection
    c2 = b.new_context(offline=True); p2 = c2.new_page()
    try:
        p2.goto(URL, timeout=15000); off2 = p2.evaluate('typeof buildFile==="function"')
    except Exception:
        off2 = False
    check('I4 a visitor without a connection gets no editor', not off2)
    c2.close()

    c3 = b.new_context(); p3 = c3.new_page()
    codes = {u: p3.request.get(BASE + u).status for u in ('/cad/download/ui-cad-offline.html', '/cad/download/', '/UI-CAD-offline.html', '/_pro/ui-cad-pro.dat')}
    check('I5 no offline download is served', all(c == 404 for c in codes.values()), codes)
    site = ''.join(p3.request.get(BASE + u).text().lower() for u in ('/', '/cad/', '/cad/about.html'))
    check('I6 no page links to a download or an offline version', 'ui-cad-offline' not in site and 'download to use offline' not in site and 'cad/download' not in site)
    check('I7 the product page no longer says sheets and printing are left out', 'not part of ui-cad online' not in site and 'later pro' not in site and 'sheets, pdf and printing' in site)
    c3.close()
    b.close()

r = subprocess.run(['node', str(ROOT / 'tools' / 'check_publish.mjs')], capture_output=True, text=True)
check('J1 the pre-deploy check passes on this build', r.returncode == 0, r.stderr)
srv.shutdown()
print(f'\n{sum(results)} of {len(results)} passed')
sys.exit(0 if all(results) else 1)
