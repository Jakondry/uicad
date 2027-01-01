#!/usr/bin/env python3
"""The move from uiproject.kz to tulbar.com: redirects, and recovery copies kept under the old address.

    python3 tests/moved_test.py

Starts `wrangler dev` twice by itself (OLD_SITE "redirect" on 8443, "keep" on 8444). Both host names are resolved to this
computer, and requests for https://tulbar.com/ are answered by the test, so nothing reaches the live sites.
Needs Python Playwright, Chrome and `npm ci`.
"""
import http.client, os, pathlib, signal, ssl, subprocess, sys, tempfile, time
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
TMP = pathlib.Path(tempfile.mkdtemp(prefix='tulcad-moved-'))
ON, OFF = 8443, 8444
OLD = f'https://uiproject.kz:{ON}'
results = []


def check(name, ok, detail=''):
    results.append(bool(ok))
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <- ' + str(detail)[:300]), flush=True)


def server(port, mode):
    log = open(TMP / f'{mode}.log', 'w')
    return subprocess.Popen(['npx', 'wrangler', 'dev', '--local', '--port', str(port), '--inspector-port', str(port + 1000), '--local-protocol', 'https',
                             '--persist-to', str(TMP / mode), '--var', f'OLD_SITE:{mode}'], cwd=ROOT, stdout=log, stderr=log, start_new_session=True)


def get(port, host, path):
    c = http.client.HTTPSConnection('127.0.0.1', port, timeout=20, context=ssl._create_unverified_context())
    c.request('GET', path, headers={'Host': host})
    r = c.getresponse()
    return r.status, r.getheader('location'), r.read()


servers = [server(ON, 'redirect'), server(OFF, 'keep')]
try:
    for port in (ON, OFF):
        for _ in range(120):
            try: get(port, 'tulbar.com', '/robots.txt'); break
            except OSError: time.sleep(.5)
        else: sys.exit(f'wrangler dev did not start on {port}; see {TMP}')

    # ---- over HTTP
    for path, to in (('/', '/'), ('/cad/', '/cad/'), ('/cad/?utm_source=li', '/cad/?utm_source=li'), ('/cad/about', '/cad/about'), ('/feedback/', '/feedback/')):
        s, l, _ = get(ON, 'uiproject.kz', path)
        check(f'A redirect: uiproject.kz{path} goes to tulbar.com with a 301', (s, l) == (301, 'https://tulbar.com' + to), (s, l))
        check(f'A keep: uiproject.kz{path} still answers itself', get(OFF, 'uiproject.kz', path)[0] == 200)
        check(f'A tulbar.com{path} answers itself in both settings', get(ON, 'tulbar.com', path)[0] == get(OFF, 'tulbar.com', path)[0] == 200)
    for path in ('/cad/app/', '/feedback.js', '/cad/app/pdf.min.js'):
        check(f'B redirect: uiproject.kz{path} still answers itself', get(ON, 'uiproject.kz', path)[0] == 200)
    check('B an old WordPress address is still 410', get(ON, 'uiproject.kz', '/?p=12')[0] == 410)
    on, off, new = get(ON, 'uiproject.kz', '/cad/app/moved.js')[2], get(OFF, 'uiproject.kz', '/cad/app/moved.js')[2], get(ON, 'tulbar.com', '/cad/app/moved.js')[2]
    check('B moved.js works only on the old address after the switch', b'location.replace' in on and b'location' not in off and b'location' not in new)

    # ---- in the browser
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(TMP / 'prof'), executable_path='/usr/bin/google-chrome', ignore_https_errors=True, accept_downloads=True,
                                                   viewport={'width': 1400, 'height': 900}, args=['--no-proxy-server', '--host-resolver-rules=MAP uiproject.kz 127.0.0.1, MAP tulbar.com 127.0.0.1'])
        ctx.route('https://tulbar.com/**', lambda r: r.fulfill(status=200, content_type='text/html', body='<title>new site</title>'))
        page = ctx.pages[0]
        page.goto(OLD + '/cad/app/?example')
        page.wait_for_url('https://tulbar.com/**', timeout=20000)
        check('C a visitor without a recovery copy lands in the new editor, ?example kept', page.url == 'https://tulbar.com/cad/app/?example', page.url)

        # a drawing made before the move: the script is empty then
        page = ctx.new_page()
        page.route('**/moved.js', lambda r: r.fulfill(content_type='text/javascript', body=''))
        page.goto(OLD + '/cad/app/'); page.wait_for_function('AS.hold===false')
        for t in ('L', '0,0', '777,0', ''):
            page.click('#cmdIn'); page.keyboard.type(t); page.keyboard.press('Enter')
        page.keyboard.press('Escape'); page.evaluate('autosaveNow()'); page.wait_for_function('S.rev===AS.rev&&!AS.busy')
        n = page.evaluate('modelEnts().length')
        check('D before the move: a recovery copy is stored', page.evaluate('listCopies().then(l=>l.length)') == 1)
        page.close()

        page = ctx.new_page(); page.goto(OLD + '/cad/app/')
        page.wait_for_selector('#movedBar'); page.wait_for_timeout(800)
        check('D after the move: a visitor with a copy stays and is asked about it', page.url.startswith(OLD) and page.evaluate("document.getElementById('recDlg').open"), page.url)
        check('D the note is readable inside the open box', page.evaluate("document.getElementById('recDlg').contains(document.getElementById('movedBar'))") and 'tulbar.com' in page.inner_text('#movedBar'))
        page.screenshot(path=str(TMP / 'moved-box.png'))
        page.click('#recDlg button[data-restore]'); page.wait_for_function('AS.hold===false'); page.wait_for_timeout(500)
        check('D the drawing is restored whole', page.evaluate('modelEnts().length') == n, n)
        check('D the note moves to the page and can be seen', page.is_visible('#movedBar') and not page.evaluate("document.getElementById('recDlg').contains(document.getElementById('movedBar'))"))
        page.screenshot(path=str(TMP / 'moved-page.png'))
        page.evaluate('S.noPicker=true'); page.click('#bSaveAs'); page.select_option('#svKind', 'draftline')
        with page.expect_download() as d: page.click('#svOk')
        f = TMP / 'taken.draftline'; d.value.save_as(f)
        page.close()

        # the saved file in the editor at the new address
        ctx.unroute('https://tulbar.com/**'); page = ctx.new_page(); page.goto(f'https://tulbar.com:{ON}/cad/app/'); page.wait_for_function('AS.hold===false')
        page.set_input_files('#fileIn', str(f)); page.wait_for_function("[...document.querySelectorAll('#log div')].some(d=>/^Opened /.test(d.textContent))")
        check('E the file opens at tulbar.com with the same objects', page.evaluate('modelEnts().length') == n)
        check('E the new address is called TulCAD and shows no note', page.title().endswith('TulCAD') and page.locator('#movedBar').count() == 0, page.title())
        ctx.close()
finally:
    for s in servers:
        try: os.killpg(s.pid, signal.SIGTERM)
        except ProcessLookupError: pass
print(f'{sum(results)} of {len(results)} passed; screenshots in {TMP}')
sys.exit(0 if results and all(results) else 1)
