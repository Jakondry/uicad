#!/usr/bin/env python3
"""Checks of the privacy and file-safety changes of 8 Dec 2026 (tools/patch_hardening.py, _headers, worker/feedback.js).

    npx wrangler dev --local --port 8787            (repository root, another terminal)
    python3 tests/hardening_test.py [part ...]      parts: recovery privacy files csv regress headers baseline (default: all)

Needs Python Playwright, Chrome, openpyxl and LibreOffice (soffice) for the CSV part. Local addresses only.
All data is synthetic: every drawing carries the markers below, so a leak would be recognisable.
The recovery part starts its own static server (tests/serve_switch.py) to serve the build of commit 3d582c9
(before the changes) and the current one from the same origin; it is skipped when that commit is not in the clone.
"""
import csv, gzip, io, json, pathlib, re, shutil, struct, subprocess, sys, tempfile, time, zlib
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
W = 'http://127.0.0.1:8787'      # wrangler dev: pages, _headers, API
P = 'http://127.0.0.1:8790'      # switchable static server
OLD_COMMIT = '3d582c9'
FN, LAY, COM, REV = 'ZZMARK-FILENAME-7731', 'ZZMARK-LAYER-4402', 'ZZMARK-COMMENT-9913', 'ZZMARK-REVIEWER-5521'
MARKS = (FN, LAY, COM, REV, 'ZZMARK')
parts = set(sys.argv[1:]) or {'recovery', 'privacy', 'files', 'csv', 'regress', 'headers', 'baseline'}
results = []
TMP = pathlib.Path(tempfile.mkdtemp(prefix='uicad-test-'))


def check(name, ok, detail=''):
    results.append((name, bool(ok)))
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <- ' + str(detail)[:400]), flush=True)


# ------------------------------------------------------------------ synthetic files
def dxf(layer=LAY, extra='', blocks='', text='REVIEW NOTE'):
    return ('0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n'
            '0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nLAYER\n0\nLAYER\n2\n%s\n70\n0\n62\n3\n6\nCONTINUOUS\n0\nENDTAB\n0\nENDSEC\n'
            '%s'
            '0\nSECTION\n2\nENTITIES\n'
            '0\nLINE\n8\n%s\n10\n-4930.25\n20\n250.5\n11\n1000\n21\n-2000.125\n'
            '0\nCIRCLE\n8\n%s\n10\n-12.5\n20\n-0.000001\n40\n33.333333\n'
            '0\nTEXT\n8\n%s\n10\n100\n20\n200\n40\n50\n1\n%s\n'
            '%s0\nENDSEC\n0\nEOF\n') % (layer, blocks, layer, layer, layer, text, extra)


def png(w=4, h=3, claim=None):
    raw = b''.join(b'\x00' + b'\x40\x80\xc0' * w for _ in range(h))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    cw, ch = claim or (w, h)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', cw, ch, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')


def pdf_bytes():
    from reportlab.pdfgen import canvas
    buf = io.BytesIO(); c = canvas.Canvas(buf, pagesize=(300, 200)); c.drawString(40, 100, 'ZZMARK-PDF synthetic page'); c.line(10, 10, 290, 190); c.save()
    return buf.getvalue()


def native(**over):
    d = {'draftline': 1, 'name': 'x', 'cur': '0', 'comments': [], 'layouts': [], 'ltypes': {}, 'blocks': {}, 'assets': {},
         'layers': [{'name': '0', 'color': '#ffffff', 'visible': True, 'locked': False}],
         'set': {'gridStep': 10, 'txtH': 2.5, 'prec': 2, 'ltscale': 1, 'units': 4},
         'ents': [{'id': 1, 'type': 'line', 'layer': '0', 'x1': 0, 'y1': 0, 'x2': 100, 'y2': 50}]}
    d.update(over); return json.dumps(d).encode()


# ------------------------------------------------------------------ browser helpers
def wait(page, expr, timeout=30000, arg=None):
    """Wait until a page expression is true. Playwright's wait_for_function is not used: it polls with eval inside the page,
    which the Content-Security-Policy under test reports, and the checks below must see only what the site itself does."""
    end = time.time() + timeout / 1000
    while True:
        if (page.evaluate(expr, arg) if arg is not None else page.evaluate(expr)): return
        if time.time() > end: raise TimeoutError('timed out waiting for: ' + expr[:120])
        page.wait_for_timeout(100)

def ready(page, old=False):
    if old: page.wait_for_timeout(1800); return
    wait(page, "typeof AS!=='undefined'&&(AS.hold===false||document.getElementById('recDlg').open)", 20000)

def open_ed(page, base, q='', old=False):
    page.goto(base + '/cad/app/' + q); ready(page, old)

def cmd(page, *lines):
    for t in lines:
        page.click('#cmdIn'); page.keyboard.type(t); page.keyboard.press('Enter')

def logs(page): return page.evaluate("[...document.querySelectorAll('#log div')].map(d=>d.textContent)")
def ents(page): return page.evaluate("modelEnts().length")
def dlg_open(page): return page.evaluate("document.getElementById('recDlg').open")
def copies(page): return page.evaluate("listCopies().then(l=>l.length)")
def idle(page): wait(page, "busy===false", 60000); page.wait_for_timeout(250)

def open_file(page, name, data, mime='application/octet-stream'):
    n = len(logs(page))
    page.set_input_files('#fileIn', {'name': name, 'mimeType': mime, 'buffer': data})
    wait(page, "n=>busy===false&&[...document.querySelectorAll('#log div')].slice(-6).some(d=>/Opened |Could not open/.test(d.textContent))&&window.__opened!==document.querySelector('#log').lastChild", 90000, arg=n)
    page.evaluate("window.__opened=document.querySelector('#log').lastChild")
    page.wait_for_timeout(300); return logs(page)

def attach(page, name, data, mime):
    page.set_input_files('#imgIn', {'name': name, 'mimeType': mime, 'buffer': data}); page.wait_for_timeout(900)

def autosaved(page, old=False):
    """wait until the drawing on screen has been written to the recovery copy"""
    if old: wait(page, "S.rev===AS.rev&&/Autosaved/.test(document.getElementById('asave').textContent)")
    else: wait(page, "S.rev===AS.rev&&!AS.busy")
    page.wait_for_timeout(200)

def add_comment(page, text, x=700, y=400):
    cmd(page, 'CM'); page.mouse.click(x, y); page.wait_for_selector('#cmArea', state='visible'); page.fill('#cmArea', text); page.keyboard.press('Control+Enter'); page.wait_for_timeout(200)

def download(page, action):
    with page.expect_download(timeout=30000) as d: action()
    f = d.value; p = TMP / f.suggested_filename; f.save_as(p); return p

def visible_text(page):
    """everything a person can read on the page: shown text, tooltips and field values of visible elements, and the tab title"""
    return page.evaluate("document.title+'\\n'+document.body.innerText+'\\n'+[...document.querySelectorAll('[title],[aria-label],input,textarea,select')].filter(e=>e.getClientRects().length).map(e=>(e.title||'')+' '+(e.getAttribute('aria-label')||'')+' '+(e.value||'')+' '+(e.tagName==='SELECT'?e.textContent:'')).join('\\n')")

def canvas_blank(page):
    """True when the drawing area shows no object (only background and grid colours)"""
    return page.evaluate("S.ents.length===0&&modelEnts().length===0&&S.comments.length===0&&S.layouts.length===0&&Object.keys(S.assets).length===0")

def watch(page, sink):
    page.add_init_script("window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective+' '+e.blockedURI+' '+e.sourceFile+':'+e.lineNumber));window.__xss=0;")
    page.on('request', lambda r: sink.append({'url': r.url, 'method': r.method, 'body': r.post_data or '', 'referer': r.headers.get('referer', '')}))


def start_static():
    rootfile = TMP / 'root.txt'; rootfile.write_text(str(ROOT))
    old = TMP / 'old'; (old / 'cad' / 'app').mkdir(parents=True)
    r = subprocess.run(['git', 'show', OLD_COMMIT + ':cad/app/index.html'], cwd=ROOT, capture_output=True)
    have_old = r.returncode == 0
    if have_old:
        (old / 'cad' / 'app' / 'index.html').write_bytes(r.stdout)
        for f in ('dwgbridge-data.js', 'pdf.min.js', 'pdf.worker.min.js'): shutil.copy(ROOT / 'cad' / 'app' / f, old / 'cad' / 'app' / f)
        shutil.copy(ROOT / 'feedback.js', old / 'feedback.js')
    import socket
    srv = None
    for _ in range(20):                      # the port may still be closing from an earlier run
        srv = subprocess.Popen([sys.executable, str(ROOT / 'tests' / 'serve_switch.py'), '8790', str(rootfile)], stderr=subprocess.DEVNULL)
        time.sleep(0.5)
        if srv.poll() is None:
            try: socket.create_connection(('127.0.0.1', 8790), timeout=1).close(); break
            except OSError: pass
        time.sleep(0.5)
    return srv, rootfile, old, have_old


with sync_playwright() as pw:
    def persistent(profile):
        return pw.chromium.launch_persistent_context(str(profile), channel='chrome', args=['--no-proxy-server'], viewport={'width': 1366, 'height': 860}, accept_downloads=True)

    srv = None
    try:
        if parts & {'recovery', 'baseline'}:
            srv, rootfile, OLD, have_old = start_static()

        # ============================================================ baseline: the build before the changes
        if 'baseline' in parts and have_old:
            print('\n--- baseline: build of commit %s (before the changes) ---' % OLD_COMMIT)
            rootfile.write_text(str(OLD)); prof = TMP / 'prof-base'; ctx = persistent(prof); page = ctx.pages[0]; reqs = []; watch(page, reqs)
            open_ed(page, P, old=True)
            ext = sorted({re.match(r'https?://[^/]+', r['url']).group(0) for r in reqs if r['url'].startswith('http') and not r['url'].startswith(P)})
            check('BASELINE old build asks other hosts for its fonts: ' + ', '.join(ext), any('fonts.googleapis.com' in e for e in ext), ext)
            open_file(page, FN + '.dxf', dxf().encode()); add_comment(page, COM); autosaved(page, old=True)
            ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; watch(page, [])
            open_ed(page, P, old=True)
            check('BASELINE old build shows the stored drawing at once, without asking (file name and layer on screen)', FN in visible_text(page) and LAY in visible_text(page) and ents(page) == 3)
            open_ed(page, P, '?example', old=True); page.wait_for_timeout(11500)
            ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; watch(page, [])
            open_ed(page, P, old=True)
            check('BASELINE old build: opening the ?example link replaced the recovery copy of the earlier drawing', FN not in visible_text(page) and ents(page) == 39, (ents(page),))
            n39 = ents(page); page.set_input_files('#fileIn', {'name': 'half.draftline', 'mimeType': 'application/octet-stream', 'buffer': native(layouts='nope')}); page.wait_for_timeout(1200)
            check('BASELINE old build: a UI-CAD file with one broken part is refused, but the drawing on screen was already half replaced (39 objects became 1)', n39 == 39 and ents(page) == 1 and 'Could not open' in logs(page)[-1], (n39, ents(page)))
            bad = native(set={'units': '"><img src=x onerror="window.__xss=1">', 'prec': 2})
            open_file(page, 'crafted.draftline', bad); page.wait_for_timeout(600)
            check('BASELINE old build: a crafted UI-CAD file runs its own script when opened', page.evaluate('window.__xss') == 1)
            open_file(page, 'f.dxf', dxf(text='=1+1').encode())
            t = download(page, lambda: page.click('#bCsvE')).read_text('utf-8-sig')
            check('BASELINE old build: CSV writes the text =1+1 as a formula cell', re.search(r',=1\+1\r?$', t, re.M) is not None, t[-200:])
            ctx.close()

        # ============================================================ 1. recovery copies
        if 'recovery' in parts:
            print('\n--- 1. recovery copies ---')
            prof = TMP / 'prof-rec'
            if have_old:
                # a copy written by the build before the changes: drawing, layer, comment, reviewer, picture and PDF underlay
                rootfile.write_text(str(OLD)); ctx = persistent(prof); page = ctx.pages[0]
                open_ed(page, P, old=True)
                open_file(page, FN + '.dxf', dxf().encode())
                add_comment(page, 'first'); page.fill('#cmBy', REV); page.keyboard.press('Enter'); add_comment(page, COM, 760, 430)
                attach(page, 'ZZMARK-underlay.png', png(), 'image/png'); page.mouse.click(600, 300); page.wait_for_timeout(300)
                attach(page, 'ZZMARK-underlay.pdf', pdf_bytes(), 'application/pdf'); page.wait_for_timeout(1500); page.mouse.click(500, 500); page.wait_for_timeout(900)
                n_old = ents(page); autosaved(page, old=True)
                stored = page.evaluate("new Promise(r=>{const q=indexedDB.open('draftline');q.onsuccess=()=>{const g=q.result.transaction('kv').objectStore('kv').getAllKeys();g.onsuccess=()=>r(g.result)}})")
                check('old build stored its copy under the old keys (doc, ents:0, asset:...)', 'doc' in stored and 'ents:0' in stored and sum(k.startswith('asset:') for k in stored) == 2, stored)
                check('old build keeps the reviewer name in localStorage (uicad.reviewer)', page.evaluate("localStorage.getItem('uicad.reviewer')") == REV)
                ctx.close()
            rootfile.write_text(str(ROOT)); ctx = persistent(prof); page = ctx.pages[0]; errs = []; page.on('pageerror', lambda e: errs.append(str(e)))
            open_ed(page, P)
            if have_old:
                # ---- browser closed and reopened, new build: asked first, nothing shown
                txt = visible_text(page)
                check('new build, browser reopened: the Recovery box is open before anything else', dlg_open(page))
                check('nothing of the stored drawing is on screen: no file name, layer, comment or reviewer text', not any(m in txt for m in MARKS), [m for m in MARKS if m in txt])
                check('the drawing area is empty and the tab title is plain "UI-CAD"', canvas_blank(page) and page.title() == 'UI-CAD', page.title())
                check('the box offers Restore, Delete and Start blank and gives only the time of the copy', page.locator('#recDlg button[data-restore]').count() == 1 and page.locator('#recDlg button[data-ask]').count() == 1 and page.locator('#recDlg button[data-blank]').inner_text() == 'Start blank' and 'Saved' in page.inner_text('#recList'))
                check('nothing is written while the question is open', page.evaluate('AS.hold') is True)
                page.screenshot(path=str(TMP / 'recovery-start.png'))
                # ---- Start blank keeps the old copy
                page.click('#recDlg button[data-blank]'); page.wait_for_timeout(400)
                check('Start blank: empty drawing, the copy is still stored', canvas_blank(page) and copies(page) == 1 and not dlg_open(page))
                cmd(page, 'L', '0,0', '500,500', ''); page.keyboard.press('Escape'); autosaved(page)
                check('work after Start blank goes to a copy of its own; the earlier copy is untouched (2 copies)', copies(page) == 2)
                ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; page.on('pageerror', lambda e: errs.append(str(e))); open_ed(page, P)
                check('browser reopened: both copies are offered, newest first, still nothing shown', dlg_open(page) and page.locator('#recDlg button[data-restore]').count() == 2 and canvas_blank(page) and not any(m in visible_text(page) for m in MARKS))
                # ---- restore the copy of the previous version
                page.locator('#recDlg button[data-restore]').nth(1).click(); wait(page, "!document.getElementById('recDlg').open"); page.wait_for_timeout(1200)
                txt = visible_text(page)
                check('Restore of the old-version copy: same objects, file name, layer, both comments, reviewer', ents(page) == n_old and FN in txt and LAY in txt and COM in txt and REV in txt, (ents(page), n_old))
                check('...with its picture and its PDF underlay', page.evaluate("Object.values(S.assets).map(a=>a.kind).sort().join()") == 'img,pdf' and page.evaluate("modelEnts().filter(e=>e.type==='image').length") == 2)
                check('...marked as having unsaved changes, and not written again until it changes', page.evaluate("S.rev!==S.savedRev&&S.rev===AS.rev&&AS.slot===''"))
                cmd(page, 'L', '0,0', '10,10', ''); page.keyboard.press('Escape'); autosaved(page)
                ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; open_ed(page, P)
                page.locator('#recDlg button[data-restore]').first.click(); wait(page, "!document.getElementById('recDlg').open"); page.wait_for_timeout(600)
                check('crash recovery still works: the line added after the restore is back after reopening the browser', ents(page) == n_old + 1, ents(page))
                # ---- ?example and the copy
                page.goto(P + '/cad/app/?example'); ready(page)
                check('?example with a stored copy: asked first, the button reads "Open the example"', dlg_open(page) and page.locator('#recDlg button[data-blank]').inner_text() == 'Open the example')
                page.click('#recDlg button[data-blank]'); page.wait_for_timeout(300)
                check('the example opens', ents(page) == 39 and 'midship' in page.evaluate('S.name'))
                page.wait_for_timeout(11500); n = copies(page)
                ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; open_ed(page, P)
                page.locator('#recDlg button[data-restore]').first.click(); wait(page, "!document.getElementById('recDlg').open"); page.wait_for_timeout(600)
                check('the ?example link did not replace the stored copy (was replaced by the old build)', n == 2 and ents(page) == n_old + 1 and FN in visible_text(page), (n, ents(page)))
            else:
                print('SKIP  commit %s is not in this clone: the old-version copy checks were not run' % OLD_COMMIT)
                open_file(page, FN + '.dxf', dxf().encode()); cmd(page, 'L', '0,0', '10,10', ''); page.keyboard.press('Escape'); autosaved(page)
            # ---- opening another file or New keeps the copy of unsaved work
            before = copies(page)
            open_file(page, 'other.dxf', dxf(layer='OTHER').encode()); page.wait_for_timeout(300)
            cmd(page, 'L', '0,0', '5,5', ''); page.keyboard.press('Escape'); autosaved(page)
            check('opening another file: the unsaved drawing keeps its copy, the new one gets its own', copies(page) == before + 1, (before, copies(page)))
            cmd(page, 'NEW'); page.wait_for_timeout(500); cmd(page, 'L', '0,0', '7,7', ''); page.keyboard.press('Escape'); autosaved(page)
            check('New: again the earlier copy is kept', copies(page) == before + 2, copies(page))
            # ---- the Recovery copy box during work: restore, delete one
            page.click('#bRec'); page.wait_for_selector('#recDlg[open]')
            check('status bar button opens the box; the drawing on screen is named, earlier copies show only a time', 'The drawing on screen' in page.inner_text('#recList') and not any(m in page.inner_text('#recDlg') for m in MARKS))
            page.screenshot(path=str(TMP / 'recovery-manage.png'))
            page.locator('#recDlg button[data-ask]').nth(1).click(); page.wait_for_timeout(200)
            check('Delete asks once more before anything is removed', 'cannot be brought back' in page.inner_text('#recList') and copies(page) == before + 2)
            page.click('#recDlg button[data-keep]'); page.wait_for_timeout(200); check('"Keep it" removes nothing', copies(page) == before + 2)
            page.locator('#recDlg button[data-ask]').nth(1).click(); page.click('#recDlg button[data-del]'); page.wait_for_timeout(500)
            check('"Yes, delete" removes that copy only', copies(page) == before + 1, copies(page))
            page.click('#recDlg button[data-blank]'); page.wait_for_timeout(200)
            ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; open_ed(page, P)
            check('browser reopened: the deleted copy is gone, the others are offered', dlg_open(page) and page.locator('#recDlg button[data-restore]').count() == before + 1, page.locator('#recDlg button[data-restore]').count())
            # ---- working without a stored copy
            page.click('#recOn'); page.wait_for_timeout(300)
            check('switching recovery copies off is possible before choosing', page.evaluate("AS.off&&localStorage.getItem('uicad.autosave')==='off'") and 'Off' in page.inner_text('#recOnNote'))
            page.click('#recDlg button[data-blank]'); page.wait_for_timeout(300)
            keys0 = page.evaluate("kvKeys().then(k=>k.length)")
            open_file(page, 'PRIVATE-' + FN + '.dxf', dxf(layer='PRIVATE-' + LAY).encode()); add_comment(page, 'PRIVATE ' + COM)
            page.fill('#cmBy', 'PRIVATE ' + REV); page.keyboard.press('Enter'); page.wait_for_timeout(11500)
            dump = page.evaluate("new Promise(r=>{const o=AS.db.transaction('kv').objectStore('kv'),g=o.getAll();g.onsuccess=()=>r(JSON.stringify(g.result))})") + page.evaluate("JSON.stringify(Object.assign({},localStorage))")
            check('recovery copies off: 11 s after opening and commenting, nothing of that drawing is in browser storage', 'PRIVATE' not in dump and page.evaluate("kvKeys().then(k=>k.length)") == keys0 and page.inner_text('#bRec') == 'Recovery copy: off', dump[:200])
            ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; open_ed(page, P)
            check('browser reopened: the choice "off" is remembered, and the private drawing is not offered', page.evaluate('AS.off') and page.locator('#recDlg button[data-restore]').count() == before + 1 and 'PRIVATE' not in visible_text(page))
            # ---- delete everything
            page.click('#recDlg button[data-ask="*"]'); page.wait_for_timeout(200); page.click('#recDlg button[data-del="*"]'); page.wait_for_timeout(700)
            check('"Delete all copies and the reviewer name": storage is empty and the editor starts blank', page.evaluate("kvKeys().then(k=>k.length)") == 0 and page.evaluate("localStorage.getItem('uicad.reviewer')") is None and not dlg_open(page) and canvas_blank(page))
            page.click('#bRec'); page.wait_for_selector('#recDlg[open]'); page.click('#recOn'); page.wait_for_timeout(300); page.click('#recDlg button[data-blank]')
            ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; open_ed(page, P)
            check('browser reopened after deleting all: no question, the example opens as on a first visit, recovery is on again', not dlg_open(page) and ents(page) == 39 and page.inner_text('#bRec') == 'Recovery copy: on')
            # ---- switching off during work deletes the copy of the drawing on screen
            cmd(page, 'L', '0,0', '9,9', ''); page.keyboard.press('Escape'); autosaved(page); n1 = copies(page)
            page.click('#bRec'); page.wait_for_selector('#recDlg[open]'); page.click('#recOn'); page.wait_for_timeout(600)
            check('switching off during work deletes the copy of the drawing on screen', n1 == 1 and copies(page) == 0 and page.evaluate("kvKeys().then(k=>k.length)") == 0)
            page.click('#recOn'); page.wait_for_timeout(300); page.click('#recDlg button[data-blank]'); autosaved(page)
            check('switching on again writes a copy', copies(page) == 1)
            # ---- a small copy left in localStorage by an old build without IndexedDB
            page.evaluate("deleteAllCopies().then(()=>localStorage.setItem('draftline.doc',JSON.stringify({ents:[{id:1,type:'line',layer:'LSLAYER',x1:0,y1:0,x2:5,y2:5}],layers:[{name:'LSLAYER',color:'#ff0000',visible:true,locked:false}],blocks:{},ltypes:{},cur:'LSLAYER',name:'ls-drawing',comments:[],layouts:[],set:{units:4}})))")
            ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; open_ed(page, P)
            check('localStorage copy of an old build: asked first, nothing shown', dlg_open(page) and 'LSLAYER' not in visible_text(page) and 'unknown time' in page.inner_text('#recList'))
            page.click('#recDlg button[data-restore]'); wait(page, "!document.getElementById('recDlg').open"); page.wait_for_timeout(300)
            check('...and it restores', ents(page) == 1 and 'LSLAYER' in visible_text(page))
            autosaved(page); check('...then moves into the normal store (one copy, localStorage entry removed)', copies(page) == 1 and page.evaluate("localStorage.getItem('draftline.doc')") is None, copies(page))
            # ---- a damaged copy cannot break the start
            page.evaluate("kvWrite(st=>st.put('garbage',AS.slot+'ents:0'))")
            ctx.close(); ctx = persistent(prof); page = ctx.pages[0]; open_ed(page, P)
            page.click('#recDlg button[data-restore]'); page.wait_for_timeout(600)
            check('a damaged copy: Restore says it could not be read, the copy is left alone, the editor still works', dlg_open(page) and 'could not be read' in page.inner_text('#recMsg') and copies(page) == 1)
            page.click('#recDlg button[data-blank]'); cmd(page, 'L', '0,0', '3,3', ''); page.keyboard.press('Escape')
            check('...Start blank works after it', ents(page) == 1)
            check('no script error during the recovery checks', not errs, errs)
            ctx.close()

        # ============================================================ 2. what leaves the device
        if 'privacy' in parts:
            print('\n--- 2. outbound requests (local Worker as staging) ---')
            prof = TMP / 'prof-priv'; ctx = persistent(prof); page = ctx.pages[0]; reqs = []; watch(page, reqs); errs = []; page.on('pageerror', lambda e: errs.append(str(e)))
            stage = {}
            def mark(name): stage[name] = len(reqs)
            open_ed(page, W); mark('load')
            open_file(page, FN + '.dxf', dxf().encode()); mark('open DXF')
            cmd(page, 'L', '0,0', '100,100', ''); page.keyboard.press('Escape'); add_comment(page, 'first'); page.fill('#cmBy', REV); page.keyboard.press('Enter'); add_comment(page, COM, 760, 430); mark('edit and comment')
            attach(page, 'ZZMARK-underlay.png', png(), 'image/png'); page.mouse.click(600, 300); page.wait_for_timeout(300)
            attach(page, 'ZZMARK-underlay.pdf', pdf_bytes(), 'application/pdf'); page.wait_for_timeout(1500); page.mouse.click(500, 500); page.wait_for_timeout(1500); mark('attach picture and PDF')
            pdf_ok = page.evaluate("[...RT.values()].filter(r=>r.page&&r.bmp).length")
            check('the PDF underlay is drawn (PDF.js with isEvalSupported:false)', pdf_ok == 1, page.evaluate("JSON.stringify([...RT.values()].map(r=>r.error||'ok'))"))
            autosaved(page); mark('autosave')
            page.reload(); ready(page); page.click('#recDlg button[data-restore]'); wait(page, "!document.getElementById('recDlg').open"); page.wait_for_timeout(1200); mark('reload and restore')
            p1 = download(page, lambda: page.click('#bCsvE')); p2 = download(page, lambda: page.click('#bCsvP')); p3 = download(page, lambda: page.click('#bPng')); mark('CSV and PNG export')
            page.evaluate('S.noPicker=true')
            def save_as(kind):
                page.click('#bSaveAs'); page.select_option('#svKind', kind); return download(page, lambda: page.click('#svOk'))
            f_native = save_as('draftline'); idle(page); f_dxf = save_as('dxf:2013'); idle(page); f_dwg = save_as('dwg:2013'); idle(page); mark('save UI-CAD, DXF, DWG')
            open_file(page, 'broken.dwg', b'AC1027' + b'\x00' * 300); open_file(page, 'notadrawing.draftline', b'{"hello":1}'); open_file(page, f_dwg.name, f_dwg.read_bytes()); mark('failed imports and DWG reopen')
            # feedback from the editor
            page.click('#bFeedback'); page.fill('dialog.fb-dlg textarea', 'synthetic feedback text'); page.fill('dialog.fb-dlg input[type=email]', 'feedback-test@example.com')
            page.click('dialog.fb-dlg button.fb-send'); page.wait_for_selector('dialog.fb-dlg .fb-done:not([hidden])'); mark('feedback from the editor')
            csp_editor = page.evaluate('window.__csp||[]')
            # feedback from the website page
            page.goto(W + '/feedback/'); page.fill('#feedbackForm textarea', 'synthetic website feedback'); page.click('#feedbackForm button.fb-send'); page.wait_for_selector('#feedbackForm .fb-done:not([hidden])'); mark('feedback from the website')
            net = [r for r in reqs if r['url'].startswith('http')]
            other = sorted({r['url'] for r in net if not r['url'].startswith(W + '/')})
            check('every request of the whole session went to this site only (no other host)', not other, other)
            leaks = [r['url'] for r in net if any(m in r['url'] or m in r['body'] or m in r['referer'] for m in MARKS)]
            check('no request carries a marker from the drawing (file name, layer, comment, reviewer) in its address, body or referrer', not leaks, leaks)
            posts = [r for r in net if r['method'] != 'GET']
            check('the only requests that send data are the two feedback submissions', len(posts) == 2 and all(r['url'] == W + '/api/feedback' and r['method'] == 'POST' for r in posts), [(r['method'], r['url']) for r in posts])
            keys = [sorted(json.loads(r['body']).keys()) for r in posts]
            check('each feedback request holds exactly: category, email, hp, id, message, source, version', all(k == ['category', 'email', 'hp', 'id', 'message', 'source', 'version'] for k in keys), keys)
            b0 = json.loads(posts[0]['body'])
            check('editor feedback: source "editor", the build version, the typed text and email, nothing else', b0['source'] == 'editor' and b0['version'].startswith('Online ') and b0['message'] == 'synthetic feedback text' and b0['email'] == 'feedback-test@example.com' and b0['hp'] == '', b0)
            print('      requests by step: ' + '; '.join('%s: %s' % (k, sorted({re.sub(r'^https?://[^/]+', '', r['url']) for r in reqs[a:b] if r['url'].startswith('http')}) or 'none')
                                                         for (k, b), a in zip(stage.items(), [0] + list(stage.values())[:-1])))
            native_txt = f_native.read_bytes()
            if native_txt[:2] == b'\x1f\x8b': native_txt = gzip.decompress(native_txt)
            check('the saved UI-CAD file holds the drawing data (layer, comment, reviewer) - it is a file on the user\'s disk, not a request', all(m.encode() in native_txt for m in (LAY, COM, REV)))
            check('no script error and no Content-Security-Policy report during the session (editor and feedback page)', not errs and not csp_editor and not page.evaluate('window.__csp||[]'), (errs, csp_editor, page.evaluate('window.__csp||[]')))
            ctx.close()

        # ============================================================ 3. files from outside
        if 'files' in parts:
            print('\n--- 3. file import and text rendering ---')
            prof = TMP / 'prof-files'; ctx = persistent(prof); page = ctx.pages[0]; reqs = []; watch(page, reqs); errs = []; page.on('pageerror', lambda e: errs.append(str(e)))
            page.on('dialog', lambda d: (page.evaluate('window.__xss=2'), d.dismiss()))
            open_ed(page, W)
            X = '"><img src=x onerror="window.__xss=1"><svg onload="window.__xss=1">\'-alert(1)-\''
            def state(): return page.evaluate("JSON.stringify([S.name,modelEnts().length,S.layers.map(l=>l.name),S.comments.length,Object.keys(S.blocks),S.rev,BLOCKS===S.blocks])")
            # --- every text a file can carry, rendered everywhere it appears
            evil = native(name=X, cur=X, set={'units': X, 'prec': X, 'gridStep': 10, 'txtH': 2.5},
                          layers=[{'name': X, 'color': X, 'visible': True, 'locked': False, 'lw': X, 'lt': X}, {'name': '0', 'color': '#ffffff', 'visible': True, 'locked': False}],
                          comments=[{'id': X, 'n': X, 'x': 10, 'y': 10, 'text': X, 'by': X, 'at': X, 'done': False}],
                          layouts=[{'name': X, 'pw': 420, 'ph': 297, 'ents': []}], ltypes={X: {'name': X, 'desc': X, 'pat': [1, -1]}},
                          blocks={X: {'bx': 0, 'by': 0, 'ents': [{'id': 9, 'type': 'line', 'layer': X, 'x1': 0, 'y1': 0, 'x2': 1, 'y2': 1}]}},
                          ents=[{'id': X, 'type': 'line', 'layer': X, 'lw': X, 'color': X, 'lt': X, 'x1': 0, 'y1': 0, 'x2': 100, 'y2': 50},
                                {'id': 2, 'type': 'text', 'layer': X, 'x': 0, 'y': 0, 'h': 10, 's': X, 'rot': 0},
                                {'id': 3, 'type': 'insert', 'layer': X, 'name': X, 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': 5, 'f': 5}},
                                {'id': 4, 'type': 'hatch', 'layer': X, 'pat': X, 'solid': False, 'sc': 1, 'ang': 0, 'loops': [{'pts': [{'x': 0, 'y': 0}, {'x': 9, 'y': 0}, {'x': 9, 'y': 9}]}]},
                                {'id': 5, 'type': 'dim', 'layer': X, 'mode': X, 'txt': X, 'h': 5, 'x1': 0, 'y1': 0, 'x2': 50, 'y2': 0, 'x3': 25, 'y3': 20}])
            lg = open_file(page, X.replace('/', '_') + '.draftline', evil)
            check('a UI-CAD file with markup in every text field opens', any('Opened' in l for l in lg), lg[-2:])
            for i in range(5):                                           # select each object so that its Properties are drawn
                page.evaluate("i=>{S.sel.clear();const e=modelEnts()[i];if(e){S.sel.add(e.id);renderProps();}}", i); page.wait_for_timeout(60)
            page.evaluate("S.sel.clear();for(const e of modelEnts())S.sel.add(e.id);renderProps()"); page.wait_for_timeout(100)
            page.evaluate("S.sel.clear();renderProps();selComment(S.comments[0].id,true)"); page.wait_for_timeout(150)
            page.evaluate("setSpace(0)"); page.wait_for_timeout(150); page.evaluate("setSpace(-1)")
            page.click('#bSaveAs'); page.wait_for_timeout(150); page.click('#svCancel'); page.click('#bRec'); page.wait_for_timeout(300); page.click('#recDlg button[data-blank]')
            injected = page.evaluate("document.querySelectorAll('#side img,#side svg[onload],.stage img,header img,#tabs img,#log img,#recDlg img,[onerror],[onload]').length")
            check('none of it ran or became an element: shown as plain text in name, layers, properties, comments, tabs, log', page.evaluate('window.__xss') == 0 and injected == 0, (page.evaluate('window.__xss'), injected))
            check('the text is on screen literally (layer name, comment, text object)', page.evaluate("X=>document.querySelector('#layers .lname').textContent===X.slice(0,255)&&document.querySelector('#comments .cmt').textContent===X", X))
            check('values that must be numbers were reset: units Not set, decimals unchanged, lineweights removed', page.evaluate("S.units===null&&typeof S.prec==='number'&&S.layers.every(l=>l.lw===undefined)&&modelEnts().every(e=>e.lw===undefined&&Number.isInteger(e.id))"))
            page.evaluate('S.noPicker=true'); page.click('#bSaveAs'); page.select_option('#svKind', 'draftline'); saved = download(page, lambda: page.click('#svOk')); idle(page)
            cmd(page, 'NEW'); page.wait_for_timeout(300); open_file(page, saved.name, saved.read_bytes())
            page.evaluate("S.sel.clear();for(const e of modelEnts())S.sel.add(e.id);renderProps();selComment(S.comments[0].id,true)"); page.wait_for_timeout(200)
            check('saved as a UI-CAD file and reopened: still plain text, nothing runs', page.evaluate('window.__xss') == 0 and page.evaluate("document.querySelectorAll('[onerror],[onload],#side img').length") == 0 and page.evaluate("X=>document.querySelector('#comments .cmt').textContent===X", X))
            autosaved(page); page.reload(); ready(page); page.click('#recDlg button[data-restore]'); wait(page, "!document.getElementById('recDlg').open"); page.wait_for_timeout(500)
            check('the same drawing through the recovery copy: still plain text', page.evaluate('window.__xss') == 0 and page.evaluate("document.querySelectorAll('[onerror],[onload],#side img').length") == 0)
            # --- DXF: markup in layer, text, block and xref names; external references are not fetched
            blocks = ('0\nSECTION\n2\nBLOCKS\n0\nBLOCK\n8\n0\n2\nXR<img src=x onerror=window.__xss=1>\n70\n4\n10\n0\n20\n0\n1\nhttp://127.0.0.1:8787/ZZMARK-xref-probe.dwg\n0\nENDBLK\n'
                      '0\nBLOCK\n8\n0\n2\nconstructor\n70\n0\n10\n0\n20\n0\n0\nLINE\n8\n0\n10\n0\n20\n0\n11\n1\n21\n1\n0\nENDBLK\n0\nENDSEC\n')
            extra = ('0\nINSERT\n8\n0\n2\nXR<img src=x onerror=window.__xss=1>\n10\n0\n20\n0\n0\nINSERT\n8\n0\n2\nconstructor\n10\n5\n20\n5\n0\nINSERT\n8\n0\n2\n__proto__\n10\n5\n20\n5\n0\nINSERT\n8\n0\n2\ntoString\n10\n5\n20\n5\n'
                     '0\nIMAGE\n8\n0\n10\n0\n20\n0\n340\nABC\n0\nINSERT\n8\n0\n2\nconstructor\n10\n0\n20\n0\n70\n30000\n71\n30000\n44\n10\n45\n10\n')
            n0 = len(reqs)
            lg = open_file(page, 'x<img src=x onerror=window.__xss=1>.dxf', dxf(layer='L<img src=x onerror=window.__xss=1>', blocks=blocks, extra=extra, text='<img src=x onerror=window.__xss=1>').encode())
            page.wait_for_timeout(400); page.click('#impMore'); page.wait_for_timeout(200)
            imp = page.inner_text('#impBody')
            check('DXF with markup in file, layer, block and xref names: opens, nothing runs', any('Opened' in l for l in lg) and page.evaluate('window.__xss') == 0 and page.evaluate("document.querySelectorAll('#impBody img,#side img,#log img,header img').length") == 0, lg[-2:])
            check('external reference: listed by name in the Import summary, not loaded (no request)', 'external references' in imp and 'XR<img' in imp and not [r['url'] for r in reqs[n0:] if 'xref-probe' in r['url']], imp[:300])
            check('block names constructor, __proto__, toString: drawn or left out without breaking the page', page.evaluate("(()=>{draw();return modelEnts().filter(e=>e.type==='insert').every(e=>Object.prototype.hasOwnProperty.call(S.blocks,e.name))})()") and not errs, errs)
            check('a block array of 30000 x 30000 copies is cut to one copy and reported', 'block arrays of more than 100000 copies' in imp and page.evaluate("modelEnts().length") < 50, (imp[-300:], page.evaluate("modelEnts().length")))
            page.click('#impDlgClose')
            # --- a refused or failed file leaves the drawing as it was
            cmd(page, 'L', '0,0', '77,77', ''); page.keyboard.press('Escape'); add_comment(page, 'keep me')
            base = state()
            def refused(name, data, expect, label):
                lg = open_file(page, name, data); last = [l for l in lg if 'Could not open' in l][-1:]
                after = state()
                check(label + ': refused with a reason, drawing on screen unchanged', bool(last) and re.search(expect, last[0]) and 'was not changed' in last[0] and after == base and not errs, (last, after == base, errs))
            refused('junk.dwg', b'AC1027' + bytes(range(256)) * 40, r'.', 'a damaged DWG')
            refused('cut.dxf', dxf().encode()[:150], r'.', 'a DXF cut off in the middle')
            refused('empty.dxf', b'', r'.', 'an empty file')
            refused('other.draftline', b'{"hello":"world"}', r'not a UI-CAD file', 'JSON that is not a drawing')
            refused('half.draftline', native(layouts='nope'), r'not a list', 'a UI-CAD file with a broken part (it used to be loaded half-way)')
            refused('tables.draftline', native(blocks=[1, 2]), r'not a table', 'a UI-CAD file whose blocks are not a table')
            refused('badjson.draftline', b'{"draftline":1,"ents":[', r'.', 'a UI-CAD file cut off in the middle')
            bomb = {('B%d' % i): {'bx': 0, 'by': 0, 'ents': [{'id': 100 + i * 100 + k, 'type': 'insert', 'layer': '0', 'name': 'B%d' % (i + 1), 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': k, 'f': 0}} for k in range(40)]} for i in range(7)}
            bomb['B7'] = {'bx': 0, 'by': 0, 'ents': [{'id': 5, 'type': 'line', 'layer': '0', 'x1': 0, 'y1': 0, 'x2': 1, 'y2': 1}]}
            t0 = time.time(); refused('bomb.draftline', native(blocks=bomb, ents=[{'id': 1, 'type': 'insert', 'layer': '0', 'name': 'B0', 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': 0, 'f': 0}}]), r'blocks inside blocks', 'blocks nested to 40^7 objects')
            check('...and it was refused quickly (%.1f s), without the page freezing' % (time.time() - t0), time.time() - t0 < 8)
            big = io.BytesIO()
            with gzip.GzipFile(fileobj=big, mode='wb', compresslevel=1) as g:
                g.write(b'{"draftline":1,"ents":['); blk = b' ' * (4 << 20)
                for _ in range(130): g.write(blk)
                g.write(b']}')
            refused('packed.draftline', big.getvalue(), r'unpacks to more than 500 MB', 'a %d KB packed file that unpacks to 520 MB' % (len(big.getvalue()) // 1024))
            refused('pic.draftline', native(assets={'a1': {'kind': 'img', 'mime': 'image/png', 'name': 'p.png', 'b64': __import__('base64').b64encode(png(claim=(30000, 30000))).decode()}}), r'30000 x 30000 pixels', 'a UI-CAD file with a 30000 x 30000 pixel picture inside')
            # --- loops of blocks are cut, the rest of the file opens
            loop = {'A': {'bx': 0, 'by': 0, 'ents': [{'id': 11, 'type': 'line', 'layer': '0', 'x1': 0, 'y1': 0, 'x2': 1, 'y2': 1}] + [{'id': 20 + k, 'type': 'insert', 'layer': '0', 'name': 'B', 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': k, 'f': 0}} for k in range(12)]},
                    'B': {'bx': 0, 'by': 0, 'ents': [{'id': 40 + k, 'type': 'insert', 'layer': '0', 'name': 'A', 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': k, 'f': 0}} for k in range(12)]}}
            t0 = time.time(); lg = open_file(page, 'loop.draftline', native(blocks=loop, ents=[{'id': 1, 'type': 'insert', 'layer': '0', 'name': 'A', 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': 0, 'f': 0}}, {'id': 2, 'type': 'nonsense'}, {'id': 3, 'type': 'pline', 'layer': '0'}, {'id': 4, 'type': 'insert', 'layer': '0', 'name': 'missing', 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': 0, 'f': 0}}]))
            page.evaluate('draw()'); page.wait_for_timeout(200)
            check('blocks that contain each other (12 x 12 references): opens in %.1f s, the loop is cut and reported, damaged objects are counted' % (time.time() - t0),
                  any('Opened' in l for l in lg) and any('inside itself' in l and '2 damaged' in l and '1 reference to a block that is not in the file' in l for l in lg) and time.time() - t0 < 8 and not errs, lg[-3:])
            # --- pictures and PDFs
            cmd(page, 'NEW'); page.wait_for_timeout(300); cmd(page, 'L', '0,0', '10,10', ''); page.keyboard.press('Escape'); n_before = ents(page)
            def no_attach(name, data, mime, expect, label):
                attach(page, name, data, mime); last = [l for l in logs(page) if 'Could not attach' in l][-1:]
                check(label + ': refused, nothing added', bool(last) and re.search(expect, last[0]) and ents(page) == n_before and page.evaluate('T===null||T.name!=="attach"'), last)
            no_attach('huge.png', png(claim=(30000, 30000)), 'image/png', r'30000 x 30000 pixels', 'a 30000 x 30000 pixel PNG (a few hundred bytes on disk)')
            no_attach('wide.png', png(claim=(20001, 10)), 'image/png', r'20001 x 10', 'a PNG wider than 20000 pixels')
            no_attach('page.html.png', b'<html><script>window.__xss=1</script></html>', 'image/png', r'not a PDF, PNG or JPG', 'a file that only claims to be a picture')
            no_attach('script.svg.jpg', b'<svg xmlns="http://www.w3.org/2000/svg" onload="window.__xss=1"/>', 'image/jpeg', r'not a PDF, PNG or JPG', 'an SVG named .jpg')
            attach(page, 'ok.png', png(), 'image/png'); page.mouse.click(600, 300); page.wait_for_timeout(400)
            check('an ordinary PNG still attaches', ents(page) == n_before + 1 and page.evaluate("Object.values(S.assets).some(a=>a.mime==='image/png')"))
            # --- clipboard from another page
            clip = json.dumps({'id': 'x', 'base': {'x': 0, 'y': 0}, 'ents': [{'id': X, 'type': 'line', 'layer': X, 'lw': X, 'x1': 0, 'y1': 0, 'x2': 5, 'y2': 5}, {'type': 'insert', 'name': 'constructor', 'layer': '0', 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': 0, 'f': 0}}], 'layers': [{'name': X, 'color': X, 'lw': X}], 'blocks': {}})
            page.evaluate("j=>{const dt=new DataTransfer();dt.setData('text/plain','UI-CAD: 2 objects (#x)');dt.setData('application/x-draftline',j);document.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));}", clip)
            page.mouse.click(640, 330); page.wait_for_timeout(300); page.evaluate("S.sel.clear();for(const e of modelEnts())S.sel.add(e.id);renderProps();draw()")
            check('objects pasted from another page are checked too: markup stays text, the loose block reference is dropped', page.evaluate('window.__xss') == 0 and page.evaluate("document.querySelectorAll('#side img,[onerror]').length") == 0 and page.evaluate("modelEnts().every(e=>e.type!=='insert')") and not errs, errs)
            check('no script error and no Content-Security-Policy report in the whole file part', not errs and not page.evaluate('window.__csp||[]'), (errs, page.evaluate('window.__csp||[]')))
            ctx.close()

        # ============================================================ 4. CSV
        if 'csv' in parts:
            print('\n--- 4. CSV exports ---')
            prof = TMP / 'prof-csv'; ctx = persistent(prof); page = ctx.pages[0]; open_ed(page, W)
            texts = ['=1+1', '+SUM(A1:A2)', '-2+3', '@SUM(1)', '=HYPERLINK("http://example.invalid","x")', "=cmd|' /C calc'!A0", '\t=1+1', 'a,b;c', 'say "hi"', 'two\nlines', 'Қазақша Ø ± 日本語 é', '-12.5', '+3', 'plain']
            layers = [{'name': n, 'color': '#ffffff', 'visible': True, 'locked': False} for n in ['0', '=LAYER()', '-minus', 'Слой, "1"']]
            E = [{'id': 1, 'type': 'line', 'layer': '=LAYER()', 'x1': -4930.25, 'y1': 250.5, 'x2': 1000, 'y2': -2000.125},
                 {'id': 2, 'type': 'circle', 'layer': '-minus', 'cx': -12.5, 'cy': -0.000001, 'r': 33.333333},
                 {'id': 3, 'type': 'point', 'layer': 'Слой, "1"', 'x': 0.1234567, 'y': -1e-7},
                 {'id': 4, 'type': 'insert', 'layer': '0', 'name': '=BLOCK()', 'm': {'a': 1, 'b': 0, 'c': 0, 'd': 1, 'e': -100.5, 'f': 200.25}}]
            E += [{'id': 10 + i, 'type': 'text', 'layer': '0', 'x': -10.5 * i, 'y': 0.25 * i, 'h': 5, 's': t, 'rot': 0} for i, t in enumerate(texts)]
            blocks = {'=BLOCK()': {'bx': 0, 'by': 0, 'ents': [{'id': 50, 'type': 'line', 'layer': '-minus', 'x1': -1.5, 'y1': -2.5, 'x2': 3.25, 'y2': 4}]}}
            open_file(page, 'csv=test.draftline', native(layers=layers, ents=E, blocks=blocks))
            pe = download(page, lambda: page.click('#bCsvE')); pp = download(page, lambda: page.click('#bCsvP'))
            re_, rp = list(csv.reader(io.StringIO(pe.read_bytes().decode('utf-8-sig'), newline=''))), list(csv.reader(io.StringIO(pp.read_bytes().decode('utf-8-sig'), newline='')))
            he, hp = re_[0], rp[0]
            num_e = ['X1', 'Y1', 'X2', 'Y2', 'CenterX', 'CenterY', 'Radius', 'StartAngle_deg', 'EndAngle_deg', 'Length', 'Area', 'Vertices', 'ID']
            num_p = ['EntityID', 'PointNo', 'X', 'Y', 'Bulge', 'Radius']
            NUM = re.compile(r'^-?\d+(\.\d+)?(e[+-]\d+)?$')
            def col(rows, h, name): return [r[h.index(name)] for r in rows[1:]]
            check('objects CSV: 17 columns as before; numeric columns hold only plain numbers or nothing', len(he) == 17 and all(NUM.match(v) or v == '' for n in num_e for v in col(re_, he, n)), he)
            check('points CSV: 10 columns as before; numeric columns hold only plain numbers or nothing', len(hp) == 10 and all(NUM.match(v) or v == '' for n in num_p for v in col(rp, hp, n)), hp)
            line = re_[1]
            check('negative and decimal coordinates are exact: -4930.25, 250.5, 1000, -2000.125', [line[he.index(k)] for k in ('X1', 'Y1', 'X2', 'Y2')] == ['-4930.25', '250.5', '1000', '-2000.125'], line)
            circ = re_[2]
            check('six decimals as before: centre -12.5, -0.000001, radius 33.333333', [circ[he.index(k)] for k in ('CenterX', 'CenterY', 'Radius')] == ['-12.5', '-0.000001', '33.333333'], circ)
            ptrow = [r for r in rp[1:] if r[hp.index('Role')] == 'point'][0]
            check('points CSV: 0.1234567 rounds to 0.123457 and -1e-7 to 0 (6 decimals, as before)', [ptrow[hp.index('X')], ptrow[hp.index('Y')]] == ['0.123457', '0'], ptrow)
            inb = [r for r in rp[1:] if r[hp.index('Block')]]
            check('points inside the block keep drawing coordinates: -102, 197.75 and -97.25, 204.25; block name is guarded', [(r[hp.index('X')], r[hp.index('Y')]) for r in inb] == [('-102', '197.75'), ('-97.25', '204.25')] and inb[0][hp.index('Block')] == "'=BLOCK()", inb)
            got = col(re_, he, 'Text')[4:]
            want = ["'=1+1", "'+SUM(A1:A2)", "'-2+3", "'@SUM(1)", '\'=HYPERLINK("http://example.invalid","x")', "'=cmd|' /C calc'!A0", "'\t=1+1", 'a,b;c', 'say "hi"', 'two\nlines', 'Қазақша Ø ± 日本語 é', '-12.5', '+3', 'plain']
            check('text cells: formula-like text gets a leading apostrophe; commas, quotes, line breaks and Unicode survive; -12.5 and +3 stay as typed', got == want, got)
            check('layer names are guarded the same way in both files', col(re_, he, 'Layer')[:3] == ["'=LAYER()", "'-minus", 'Слой, "1"'] and "'=LAYER()" in col(rp, hp, 'Layer') and "'-minus" in col(rp, hp, 'Layer'), col(re_, he, 'Layer')[:3])
            check('the file starts with a UTF-8 mark and uses CRLF line ends', pe.read_bytes()[:3] == b'\xef\xbb\xbf' and b'\r\n' in pe.read_bytes())
            # --- opened by LibreOffice Calc with formulas evaluated on import
            import openpyxl
            ver = subprocess.run(['soffice', '--version'], capture_output=True, text=True).stdout.strip()
            def calc(path):
                out = TMP / 'lo'; out.mkdir(exist_ok=True)
                subprocess.run(['soffice', '--headless', '--convert-to', 'xlsx:Calc MS Excel 2007 XML', '--infilter=CSV:44,34,76,1,,0,false,true,false,false,false,0,true', '--outdir', str(out), str(path)], capture_output=True, timeout=180)
                return openpyxl.load_workbook(out / (path.stem + '.xlsx')).active
            ctl = TMP / 'control.csv'; ctl.write_bytes(b'\xef\xbb\xbfA,B\r\n=1+1,x\r\n')
            cv = calc(ctl)['A2']
            check('control: the same import does turn an unguarded =1+1 into a formula (so the next checks mean something)', cv.data_type == 'f' or cv.value in (2, '=1+1'), (cv.data_type, cv.value))
            for label, path, hdr, textcols, numcols in (('objects', pe, he, ['Layer', 'Text', 'Type'], ['X1', 'Y1', 'X2', 'Y2', 'CenterX', 'CenterY', 'Radius']), ('points', pp, hp, ['Layer', 'Block', 'Role', 'Type'], ['X', 'Y'])):
                ws = calc(path); cells = [c for row in ws.iter_rows(min_row=2) for c in row]
                formulas = [c.coordinate + '=' + str(c.value) for c in cells if c.data_type == 'f' or (isinstance(c.value, str) and c.value.startswith('=') )]
                check('%s CSV in %s (formulas evaluated on import): no cell became a formula' % (label, ver.split(' (')[0] if ver else 'LibreOffice'), not formulas, formulas)
                ci = {h: i for i, h in enumerate(hdr)}
                bad_t = [c.coordinate for row in ws.iter_rows(min_row=2) for n in textcols for c in [row[ci[n]]] if c.value is not None and not isinstance(c.value, (str, int, float))]   # a text that is a plain number (layer 0, the text -12.5) reads as that number
                bad_n = [c.coordinate + '=' + repr(c.value) for row in ws.iter_rows(min_row=2) for n in numcols for c in [row[ci[n]]] if c.value is not None and not isinstance(c.value, (int, float))]
                check('%s CSV in LibreOffice: text columns are text, coordinate columns are numbers' % label, not bad_t and not bad_n, (bad_t, bad_n))
                if label == 'objects':
                    r1 = [ws.cell(row=2, column=ci[k] + 1).value for k in ('X1', 'Y1', 'X2', 'Y2')]
                    check('objects CSV in LibreOffice: the line reads -4930.25, 250.5, 1000, -2000.125 as numbers', r1 == [-4930.25, 250.5, 1000, -2000.125], r1)
                    tx = [ws.cell(row=r, column=ci['Text'] + 1).value for r in range(6, 6 + len(texts))]
                    check('objects CSV in LibreOffice: "=1+1" is shown as the text \'=1+1; -12.5 and +3 became the numbers -12.5 and 3', tx[0] == "'=1+1" and tx[11] == -12.5 and tx[12] == 3 and tx[10] == 'Қазақша Ø ± 日本語 é' and tx[9] == 'two\nlines', tx)
            print('      checked with: ' + ver)
            ctx.close()

        # ============================================================ the editor still does its ordinary work
        if 'regress' in parts:
            print('\n--- regression: ordinary editor work after the changes ---')
            prof = TMP / 'prof-reg'; ctx = persistent(prof); page = ctx.pages[0]; errs = []; watch(page, []); page.on('pageerror', lambda e: errs.append(str(e)))
            open_ed(page, W)
            check('first visit: the example opens (39 objects, 1 block, millimetres), no question asked', ents(page) == 39 and not dlg_open(page) and page.evaluate("Object.keys(S.blocks).length===1&&S.units===4"))
            pts = list(csv.reader(io.StringIO(download(page, lambda: page.click('#bCsvP')).read_bytes().decode('utf-8-sig'), newline='')))
            hp = pts[0]; xy = {(r[hp.index('X')], r[hp.index('Y')]) for r in pts[1:]}
            check('example CSV: points: 155 rows, flange tips (-4930, 250), (-4930, 950), (-4930, 4250) and bilge centre (5400, 600) radius 600, as verified on 6 Dec', len(pts) - 1 == 155 and {('-4930', '250'), ('-4930', '950'), ('-4930', '4250')} <= xy and any(r[hp.index('X')] == '5400' and r[hp.index('Y')] == '600' and r[hp.index('Radius')] == '600' for r in pts[1:]), len(pts) - 1)
            cmd(page, 'NEW'); page.wait_for_timeout(300)
            cmd(page, 'L', '0,0', '1000,500', ''); page.keyboard.press('Escape'); cmd(page, 'C', '200,200', '75'); page.keyboard.press('Escape')
            cmd(page, 'REC', '-50,-50', '300,120'); page.keyboard.press('Escape'); add_comment(page, 'regression comment')
            n = ents(page); sig = page.evaluate("JSON.stringify(modelEnts().map(e=>e.type).sort())")
            check('drawing by typed commands works (line, circle, rectangle, comment)', n == 3 and page.evaluate('S.comments.length') == 1, (n, sig))
            page.keyboard.press('Control+z'); a1 = page.evaluate('S.comments.length'); page.keyboard.press('Control+y'); a2 = page.evaluate('S.comments.length')
            check('undo and redo', a1 == 0 and a2 == 1, (a1, a2))
            page.evaluate('S.noPicker=true')
            def save_as(kind):
                page.click('#bSaveAs'); page.select_option('#svKind', kind); f = download(page, lambda: page.click('#svOk')); idle(page); return f
            files = {k: save_as(k) for k in ('draftline', 'dxf:2013', 'dwg:2013', 'dxf:2000', 'dwg:2018')}
            for k, f in files.items():
                lg = open_file(page, f.name, f.read_bytes())
                same = page.evaluate("JSON.stringify(modelEnts().map(e=>e.type).sort())") == sig
                geo = page.evaluate("(()=>{const l=modelEnts().find(e=>e.type==='line'),c=modelEnts().find(e=>e.type==='circle');return l&&c&&Math.abs(l.x2-1000)<1e-6&&Math.abs(l.y2-500)<1e-6&&Math.abs(c.r-75)<1e-6&&Math.abs(c.cx-200)<1e-6})()")
                check('saved as %s and reopened: same objects and coordinates%s' % (k, ', comment kept' if k == 'draftline' else ''), same and geo and (k != 'draftline' or page.evaluate("S.comments.length===1&&S.comments[0].text==='regression comment'")) and not any('Check this drawing' in l for l in lg), lg[-2:])
            page.keyboard.press('Control+z'); page.wait_for_timeout(200)
            check('Undo after opening a file brings the previous drawing back', page.evaluate("JSON.stringify(modelEnts().map(e=>e.type).sort())") == sig)
            autosaved(page); page.goto(W + '/cad/app/?example'); ready(page)
            check('reload after the 10-second copy was written: the question appears', dlg_open(page))
            page.click('#recDlg button[data-blank]'); page.wait_for_timeout(300)
            check('?example: opens the example and the address is cleaned', ents(page) == 39 and page.url == W + '/cad/app/')
            check('no script error and no Content-Security-Policy report', not errs and not page.evaluate('window.__csp||[]'), errs)
            ctx.close()

        # ============================================================ 6. headers
        if 'headers' in parts:
            print('\n--- 6. response headers (local Worker) ---')
            b = pw.chromium.launch(channel='chrome', args=['--no-proxy-server']); ctx = b.new_context(); api = ctx.request
            for path in ('/', '/cad/', '/cad/app/', '/feedback/', '/admin/feedback/'):
                h = api.get(W + path).headers
                need = {'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY', 'cross-origin-opener-policy': 'same-origin'}
                # the private table's policy is enforced (it holds the access key); the other pages report only
                which = 'content-security-policy' if path.startswith('/admin/') else 'content-security-policy-report-only'
                other = 'content-security-policy-report-only' if path.startswith('/admin/') else 'content-security-policy'
                check('%s: nosniff, frame DENY, opener policy, referrer policy, permissions policy, %s' % (path, 'enforced CSP' if path.startswith('/admin/') else 'report-only CSP'),
                      all(h.get(k) == v for k, v in need.items()) and 'referrer-policy' in h and 'permissions-policy' in h and "frame-ancestors 'none'" in h.get(which, '') and other not in h and ', ' not in h.get(which, '').replace("', '", ''), {k: h.get(k) for k in list(need) + [which, other]})
            h = api.get(W + '/cad/app/').headers
            check('/cad/app/: the policy allows no other host, names the two inline scripts by hash, and sends no referrer', "default-src 'none'" in h['content-security-policy-report-only'] and h['content-security-policy-report-only'].count("'sha256-") == 2 and 'http' not in h['content-security-policy-report-only'] and h.get('referrer-policy') == 'no-referrer', h.get('content-security-policy-report-only'))
            check('/cad/app/ is sent with no-transform, so Cloudflare does not add its analytics script to the editor page', 'no-transform' in h.get('cache-control', ''), h.get('cache-control'))
            h = api.get(W + '/admin/feedback/').headers
            check('/admin/feedback/: never cached, not indexed', 'no-store' in h.get('cache-control', '') and 'noindex' in h.get('x-robots-tag', ''), h)
            r = api.post(W + '/api/feedback', data='{}', headers={'content-type': 'application/json'})
            check('API answers carry nosniff and no-store', r.headers.get('x-content-type-options') == 'nosniff' and 'no-store' in r.headers.get('cache-control', ''), r.headers)
            r = api.post(W + '/api/feedback', data='{"message":"' + 'x' * 70000 + '"}', headers={'content-type': 'application/json'})
            check('a request body over the size limit is refused (413) before it is read as a form', r.status == 413, r.status)
            for path in ('/_headers', '/tools/patch_hardening.py', '/tests/hardening_test.py', '/worker/feedback.js', '/wrangler.jsonc'):
                check('%s is not served' % path, api.get(W + path).status == 404, api.get(W + path).status)
            check('the font files are served from this site', api.get(W + '/cad/app/fonts/fonts.css').status == 200 and api.get(W + '/cad/app/fonts/ibm-plex-mono-latin-400-normal.woff2').status == 200)
            # every page loaded in a browser: no policy report
            page = ctx.new_page(); page.add_init_script("window.__csp=[];document.addEventListener('securitypolicyviolation',e=>window.__csp.push(e.violatedDirective+' '+e.blockedURI))")
            msgs = []; page.on('console', lambda m: msgs.append(m.text) if 'Content Security Policy' in m.text or 'Report Only' in m.text else None)
            for path in ('/', '/cad/', '/cad/about', '/feedback/', '/admin/feedback/', '/cad/app/'):
                page.goto(W + path); page.wait_for_timeout(900)
                check('%s loads in Chrome without a Content-Security-Policy report' % path, not page.evaluate('window.__csp') and not msgs, (page.evaluate('window.__csp'), msgs[:2])); msgs.clear()
            b.close()
    finally:
        if srv: srv.terminate()

bad = [n for n, ok in results if not ok]
print('\n%d of %d checks passed' % (len(results) - len(bad), len(results)))
if bad: print('FAILED:\n  ' + '\n  '.join(bad)); sys.exit(1)
