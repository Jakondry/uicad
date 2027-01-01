#!/usr/bin/env python3
"""End-to-end checks of "Send feedback" against a local copy of the site.

    npx wrangler dev --local --port 8787          (in the repository root, in another terminal)
    python3 tests/feedback_test.py [http://127.0.0.1:8787]

Needs Python Playwright and Chrome. The script adds a staff key to the LOCAL database only (wrangler d1 execute --local).
Never point it at the live site: it writes test rows.
"""
import hashlib, json, subprocess, sys, pathlib, re
from playwright.sync_api import sync_playwright

B = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8787'
assert re.match(r'^http://(127\.0\.0\.1|localhost)(:\d+)?$', B), 'local addresses only'
ROOT = pathlib.Path(__file__).resolve().parent.parent
WR = sys.argv[2] if len(sys.argv) > 2 else 'npx wrangler'
KEY = 'local-test-key-0123456789abcdefghij'
VER = re.search(r'data-version="([^"]+)"', (ROOT / 'cad' / 'app' / 'index.html').read_text(encoding='utf-8')).group(1)  # the build the editor reports
results = []

def check(name, ok, detail=''):
    results.append(bool(ok)); print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok else '   <- ' + str(detail)))

def sql(q):
    r = subprocess.run(WR.split() + ['d1', 'execute', 'uicad-orders', '--local', '--json', '--command', q], cwd=ROOT, capture_output=True, text=True)
    out = r.stdout[r.stdout.find('['):]
    return json.loads(out)[0]['results']

def rows(): return sql('SELECT * FROM feedback ORDER BY created_at')

sql("DELETE FROM feedback"); sql("DELETE FROM staff_keys")
sql("INSERT INTO staff_keys (label, key_hash, created_at) VALUES ('test', '%s', '2026-12-07T00:00:00Z')" % hashlib.sha256(KEY.encode()).hexdigest())

with sync_playwright() as p:
    b = p.chromium.launch(channel='chrome', args=['--no-proxy-server'])
    ctx = b.new_context(viewport={'width': 1366, 'height': 860})
    api = ctx.request
    def post(body, headers=None):
        h = {'content-type': 'application/json'}; h.update(headers or {})
        return api.post(B + '/api/feedback', data=json.dumps(body), headers=h)
    UID = '00000000-0000-4000-8000-%012d'

    # ---------- API: who may do what ----------
    check('public cannot read: GET /api/feedback is refused', api.get(B + '/api/feedback').status == 405)
    check('list without a key is refused (401)', api.get(B + '/api/feedback/admin/items').status == 401)
    check('list with a wrong key is refused (401)', api.get(B + '/api/feedback/admin/items', headers={'authorization': 'Bearer ' + 'x' * 40}).status == 401)
    check('status change without a key is refused (401)', api.post(B + '/api/feedback/admin/items/' + UID % 1, data='{"status":"Closed"}', headers={'content-type': 'application/json'}).status == 401)
    check('key change without a key is refused (401)', api.post(B + '/api/feedback/admin/key').status == 401)
    r = post({'id': UID % 1, 'category': 'nonsense', 'message': 'x', 'source': 'website'}); check('unknown category refused', r.status == 400)
    r = post({'id': UID % 1, 'category': 'other', 'message': '   ', 'source': 'website'}); check('empty message refused', r.status == 400)
    r = post({'id': UID % 1, 'category': 'other', 'message': 'x' * 4001, 'source': 'website'}); check('message over 4000 characters refused', r.status == 400)
    r = post({'id': UID % 1, 'category': 'other', 'message': 'x', 'email': 'not-an-email', 'source': 'website'}); check('bad email refused', r.status == 400)
    r = post({'id': 'abc', 'category': 'other', 'message': 'x', 'source': 'website'}); check('bad id refused', r.status == 400)
    r = post({'id': UID % 1, 'category': 'other', 'message': 'x', 'source': 'elsewhere'}); check('unknown source refused', r.status == 400)
    r = post({'id': UID % 1, 'category': 'other', 'message': 'x', 'source': 'website'}, {'origin': 'https://evil.example'}); check('another site cannot post the form (403)', r.status == 403)
    r = post({'id': UID % 1, 'category': 'other', 'message': 'spam', 'source': 'website', 'hp': 'filled'}); check('automatic sender: answered, nothing saved', r.status == 200 and len(rows()) == 0)
    r = api.post(B + '/api/feedback', data='id=1', headers={'content-type': 'application/x-www-form-urlencoded'}); check('plain form post refused (415)', r.status == 415)
    check('nothing saved by refused requests', len(rows()) == 0)
    check('server files are not served', all(api.get(B + u).status == 404 for u in ['/worker/feedback.js', '/worker/schema.sql', '/wrangler.jsonc', '/tools/add_feedback.py', '/tests/feedback_test.py', '/.assetsignore']))

    # flood limit for all visitors together: with 60 records in the last hour the next new one is refused
    now = api.get(B + '/api/feedback').headers.get('date')
    sql("WITH RECURSIVE c(i) AS (SELECT 1 UNION ALL SELECT i+1 FROM c WHERE i<60) INSERT INTO feedback (id, created_at, source, category, message) SELECT printf('ffffffff-0000-4000-8000-%012d', i), strftime('%Y-%m-%dT%H:%M:%fZ','now'), 'Website', 'Other', 'old' FROM c")
    r = post({'id': UID % 2, 'category': 'other', 'message': 'one too many', 'source': 'website'})
    check('flood: with 60 records in the last hour the next one is refused (429), nothing saved', r.status == 429 and len(rows()) == 60 and 'try again' in r.json()['error'].lower(), r.status)
    sql("DELETE FROM feedback")

    # ---------- website: footer link and form ----------
    pg = ctx.new_page()
    errs = []; pg.on('pageerror', lambda e: errs.append(str(e)))
    for path, want in [('/', 'feedback/'), ('/cad/', '../feedback/'), ('/cad/about.html', '../feedback/')]:
        pg.goto(B + path)
        a = pg.locator('footer a', has_text='Send feedback')
        check('footer link "Send feedback" on ' + path, a.count() == 1 and a.get_attribute('href') == want)
    pg.goto(B + '/'); pg.locator('footer a', has_text='Send feedback').click(); pg.wait_for_selector('.fb form')
    check('footer link opens the form page', pg.url == B + '/feedback/')
    cats = pg.locator('.fb .fb-cat span').all_inner_texts()
    check('three categories', cats == ['Report a problem', 'Suggest an improvement', 'Other'], cats)
    check('problem hint', pg.locator('.fb .fb-field .fb-hint').first.inner_text() == 'What were you trying to do, and what happened?')
    check('email hint', 'Leave your email if you’d like a reply.' in pg.locator('.fb').inner_text())
    check('email marked optional', '(optional)' in pg.locator('.fb').inner_text())
    sent = []
    pg.on('request', lambda q: sent.append(q) if q.url.endswith('/api/feedback') else None)
    pg.click('.fb .fb-send')
    check('empty message: not sent, error shown', len(sent) == 0 and pg.locator('.fb .fb-err:visible').count() == 1)
    pg.fill('.fb textarea', 'Website test without email'); pg.fill('.fb input[type=email]', 'nope'); pg.click('.fb .fb-send')
    check('bad email: not sent, text kept', len(sent) == 0 and pg.input_value('.fb textarea') == 'Website test without email')
    pg.fill('.fb input[type=email]', '')

    # success appears only after the server has saved: hold the answer back and look
    hold = {'route': None}
    def holder(route): hold['route'] = route
    pg.route('**/api/feedback', holder)
    pg.click('.fb .fb-send'); pg.wait_for_timeout(300)
    pg.evaluate("document.querySelector('.fb form').requestSubmit(); document.querySelector('.fb form').requestSubmit()")  # two more attempts while sending
    pg.wait_for_timeout(300)
    check('while sending: no success message yet', pg.locator('.fb .fb-done').is_hidden())
    check('while sending: button disabled, says Sending', pg.locator('.fb .fb-send').is_disabled() and 'Sending' in pg.locator('.fb .fb-send').inner_text())
    check('double click and repeated Enter: one request only', len(sent) == 1, len(sent))
    hold['route'].continue_(); pg.wait_for_selector('.fb .fb-done:visible'); pg.unroute('**/api/feedback')
    pg.wait_for_selector('.fb .fb-done:visible')
    check('success message after saving', 'Your feedback has been saved' in pg.locator('.fb .fb-done').inner_text())
    rs = rows()
    check('website submission saved once', len(rs) == 1, rs)
    r0 = rs[0] if rs else {}
    check('website row: source Website, no email, no version, status New, category, message',
          r0.get('source') == 'Website' and r0.get('email') is None and r0.get('app_version') is None and r0.get('status') == 'New'
          and r0.get('category') == 'Report a problem' and r0.get('message') == 'Website test without email', r0)
    check('website row has a date', re.match(r'^2\d{3}-\d\d-\d\dT', r0.get('created_at', '')) is not None)
    check('only the listed columns exist', sorted(r0.keys()) == sorted(['id', 'created_at', 'source', 'app_version', 'category', 'message', 'email', 'status', 'updated_at']), list(r0.keys()))

    # failed submission on the website: text kept, retry, one record
    pg.click('text=Send another message')
    pg.click('.fb .fb-cat:nth-child(2)')
    check('hint follows the category', pg.locator('.fb .fb-field .fb-hint').first.inner_text() == 'What would you like to be able to do?')
    pg.fill('.fb textarea', 'Idea from the website'); pg.fill('.fb input[type=email]', 'site@example.com')
    pg.route('**/api/feedback', lambda route: route.abort())
    pg.click('.fb .fb-send'); pg.wait_for_selector('.fb .fb-status:visible')
    check('failure: message shown, text and email kept, no success', 'not sent' in pg.locator('.fb .fb-status').inner_text() and pg.input_value('.fb textarea') == 'Idea from the website'
          and pg.input_value('.fb input[type=email]') == 'site@example.com' and pg.locator('.fb .fb-done').is_hidden())
    check('failure: button offers a retry', pg.locator('.fb .fb-send').inner_text() == 'Try again')
    check('failure: nothing saved', len(rows()) == 1)
    # the request reaches the server but the answer is lost: the retry must not make a second record
    def lost(route): route.fetch(); route.abort()
    pg.unroute('**/api/feedback'); pg.route('**/api/feedback', lost)
    pg.click('.fb .fb-send'); pg.wait_for_timeout(1200)
    check('answer lost: still shown as not sent', pg.locator('.fb .fb-status').is_visible() and pg.locator('.fb .fb-done').is_hidden())
    check('answer lost: the server did save it', len(rows()) == 2)
    pg.unroute('**/api/feedback')
    pg.fill('.fb textarea', 'Idea from the website, corrected')
    pg.click('.fb .fb-send'); pg.wait_for_selector('.fb .fb-done:visible')
    rs = rows()
    check('retry after a lost answer: still one record for this form', len(rs) == 2, len(rs))
    check('retry carried the corrected text', rs[-1]['message'] == 'Idea from the website, corrected' and rs[-1]['category'] == 'Suggest an improvement' and rs[-1]['email'] == 'site@example.com', rs[-1])
    check('success names the reply address', 'site@example.com' in pg.locator('.fb .fb-done').inner_text())
    check('no script errors on the website pages', not errs, errs)

    # ---------- editor ----------
    ed = ctx.new_page(); eerrs = []; ed.on('pageerror', lambda e: eerrs.append(str(e)))
    navs = []; ed.on('framenavigated', lambda f: navs.append(f.url) if f == ed.main_frame else None)
    ed.goto(B + '/cad/app/?example'); ed.wait_for_function("typeof S==='object' && S.ents.length>0"); ed.wait_for_timeout(800)
    del navs[:]  # the editor itself tidies ?example out of the address once, on loading
    ids = ed.evaluate("[...document.querySelectorAll('header.top button')].map(b=>b.id)")
    check('editor: "Send feedback" button right after Help', ids.index('bFeedback') == ids.index('bHelp') + 1 and ed.inner_text('#bFeedback') == 'Send feedback', ids)
    check('editor: "Add comment" is still there', ed.locator('button', has_text='Add comment').count() >= 1)
    # unsaved work: draw a line, add a pinned comment, zoom and pan
    ed.click('#cmdIn'); ed.keyboard.type('L'); ed.keyboard.press('Enter'); ed.keyboard.type('0,0'); ed.keyboard.press('Enter'); ed.keyboard.type('1234,567'); ed.keyboard.press('Enter'); ed.keyboard.press('Enter')
    ed.evaluate("S.comments=[...S.comments,{id:'t1',n:1,x:10,y:20,text:'SECRET-PINNED-COMMENT',done:false,by:'',at:'',mod:''}]")
    cv = ed.locator('canvas').first.bounding_box()
    ed.mouse.move(cv['x'] + cv['width'] * .4, cv['y'] + cv['height'] * .5); ed.mouse.wheel(0, -480); ed.wait_for_timeout(300)
    snap = "JSON.stringify({n:S.ents.length,cam:S.cam,rev:S.rev,saved:S.savedRev,sel:[...S.sel],cm:S.comments.length,name:S.name,space:S.space,last:S.ents[S.ents.length-1]})"
    before = ed.evaluate(snap); bj = json.loads(before)
    check('editor: there is unsaved work to protect', bj['n'] == 40 and bj['rev'] != bj['saved'], before)
    ed.click('#bFeedback'); ed.wait_for_selector('dialog.fb-dlg[open]')
    check('editor: the form opens as a dialog over the drawing', ed.evaluate("document.querySelector('dialog.fb-dlg').matches(':modal')") and ed.url.startswith(B + '/cad/app/'))
    check('editor: same fields as the website form', ed.locator('dialog .fb-cat span').all_inner_texts() == cats and ed.locator('dialog textarea').count() == 1 and ed.locator('dialog input[type=email]').count() == 1)
    check('editor: says the drawing stays on the device', 'stay on your device' in ed.inner_text('dialog.fb-dlg'))
    check('editor: comment editor did not open', ed.evaluate("!T || T.name!=='comment'") if ed.evaluate("typeof T!=='undefined'") else True)
    ed.keyboard.type('L C M E Z delete me 0,0 '); ed.keyboard.press('Delete'); ed.keyboard.press('Backspace'); ed.keyboard.press('Enter'); ed.keyboard.type('line two'); ed.keyboard.press('Control+z'); ed.keyboard.press('F8')
    check('editor: typing in the form does not reach the drawing', ed.evaluate(snap) == before, ed.evaluate(snap))
    typed = ed.input_value('dialog textarea')
    # Esc closes the form and keeps the draft
    ed.keyboard.press('Escape'); ed.wait_for_timeout(200)
    check('editor: Esc closes the form; drawing untouched', ed.locator('dialog.fb-dlg[open]').count() == 0 and ed.evaluate(snap) == before)
    ed.click('#bFeedback'); ed.wait_for_selector('dialog.fb-dlg[open]')
    check('editor: draft is still there on reopening', ed.input_value('dialog textarea') == typed and len(typed) > 10, typed)
    ed.fill('dialog textarea', 'Editor test: fillet between two lines failed.'); ed.fill('dialog input[type=email]', 'tester@example.com')
    bodies = []
    ed.on('request', lambda q: bodies.append(q.post_data) if q.url.endswith('/api/feedback') else None)
    ed.route('**/api/feedback', lambda route: route.abort())
    ed.click('dialog .fb-send'); ed.wait_for_selector('dialog .fb-status:visible')
    check('editor: failed submission keeps text and email', ed.input_value('dialog textarea') == 'Editor test: fillet between two lines failed.' and ed.input_value('dialog input[type=email]') == 'tester@example.com'
          and ed.inner_text('dialog .fb-send') == 'Try again')
    check('editor: failed submission leaves the drawing as it was', ed.evaluate(snap) == before)
    n0 = len(rows())
    ed.unroute('**/api/feedback'); ed.click('dialog .fb-send'); ed.wait_for_selector('dialog .fb-done:visible')
    check('editor: retry succeeds', 'has been saved' in ed.inner_text('dialog .fb-done'))
    rs = rows(); mine = [r for r in rs if r['source'] == 'TulCAD editor']
    check('editor submission saved once', len(rs) == n0 + 1 and len(mine) == 1, rs)
    m = mine[0] if mine else {}
    check('editor row: source, version, email, status New', m.get('app_version') == VER and m.get('email') == 'tester@example.com' and m.get('status') == 'New' and m.get('category') == 'Report a problem', m)
    last = json.loads(bodies[-1])
    check('editor sends only the form fields and metadata', sorted(last.keys()) == ['category', 'email', 'hp', 'id', 'message', 'source', 'version'], list(last.keys()))
    joined = ' '.join(x or '' for x in bodies)
    check('editor request has no drawing, file name or pinned comment', 'SECRET-PINNED-COMMENT' not in joined and 'midship' not in joined.lower() and '1234' not in joined and len(bodies[-1]) < 400, len(bodies[-1]))
    ed.click('text=Back to the drawing'); ed.wait_for_timeout(200)
    check('editor: back at the same drawing, zoom and unsaved state', ed.locator('dialog.fb-dlg[open]').count() == 0 and ed.evaluate(snap) == before, ed.evaluate(snap))
    check('editor: page was never reloaded or left', navs == [] and ed.evaluate("performance.getEntriesByType('navigation').length") == 1, navs)
    ed.keyboard.press('Control+z'); ed.wait_for_timeout(150)
    check('editor: shortcuts work again after closing (Ctrl+Z undoes the line)', ed.evaluate("S.ents.length") == 39)
    ed.click('#bFeedback'); ed.wait_for_selector('dialog.fb-dlg[open]')
    check('editor: form is empty for the next message', ed.input_value('dialog textarea') == '' and ed.locator('dialog form').is_visible())
    ed.keyboard.press('Escape')
    ed.locator('button', has_text='Add comment').first.click(); ed.wait_for_timeout(200)
    check('editor: "Add comment" still starts the pinned-comment tool, not the form', ed.locator('dialog.fb-dlg[open]').count() == 0 and ed.evaluate("!!T && T.name") == 'comment', ed.evaluate("T && T.name"))
    check('no script errors in the editor', not eerrs, eerrs)

    # phone-size touch screen
    ph = b.new_context(viewport={'width': 390, 'height': 760}, has_touch=True, is_mobile=True, device_scale_factor=2)
    pp = ph.new_page(); pp.goto(B + '/cad/app/'); pp.wait_for_function("typeof S==='object'"); pp.wait_for_timeout(600)
    pp.locator('#bFeedback').scroll_into_view_if_needed(); pp.locator('#bFeedback').tap(); pp.wait_for_selector('dialog.fb-dlg[open]')
    box = pp.locator('dialog.fb-dlg').bounding_box()
    check('phone: dialog fits the screen', box['x'] >= 0 and box['x'] + box['width'] <= 390 and box['y'] >= 0 and box['y'] + box['height'] <= 760, box)
    check('phone: text fields are 16 px (no zoom on focus)', pp.evaluate("getComputedStyle(document.querySelector('dialog textarea')).fontSize") == '16px')
    pp.screenshot(path='/tmp/fb_phone.png')
    pp.goto(B + '/feedback/'); pp.wait_for_selector('.fb form')
    check('phone: form page has no sideways scroll', pp.evaluate("document.documentElement.scrollWidth<=390"))
    ph.close()

    # ---------- private table ----------
    ad = ctx.new_page(); aerrs = []; ad.on('pageerror', lambda e: aerrs.append(str(e)))
    ad.goto(B + '/admin/feedback/'); ad.wait_for_selector('#signin:visible')
    check('table page asks for the access key and shows nothing', ad.locator('#table').is_hidden() and ad.locator('#rows tr').count() == 0)
    check('table page is marked noindex', ad.locator('meta[name=robots]').get_attribute('content').startswith('noindex'))
    ad.fill('#key', 'wrong-key-wrong-key-wrong-key-123'); ad.click('#open'); ad.wait_for_selector('#keyMsg:visible')
    check('wrong key: refused, nothing shown', 'not valid' in ad.inner_text('#keyMsg') and ad.locator('#table').is_hidden())
    ad.fill('#key', KEY); ad.check('#keep'); ad.click('#open'); ad.wait_for_selector('#table:visible')
    n = ad.locator('#rows tr').count()
    check('table lists every submission once', n == len(rows()) == 3, n)
    txt = ad.inner_text('#rows')
    check('table shows source, version, category, message, email', all(s in txt for s in ['Website', 'TulCAD editor', 'version ' + VER, 'Report a problem', 'Suggest an improvement', 'Editor test: fillet', 'tester@example.com', 'not given']), txt)
    check('counts: 3 new', 'New 3' in ad.inner_text('#counts').replace('\n', ' '), ad.inner_text('#counts'))
    ad.select_option('#fCat', 'Suggest an improvement'); ad.wait_for_timeout(500)
    check('filter by category', ad.locator('#rows tr').count() == 1 and 'Idea from the website' in ad.inner_text('#rows'))
    ad.select_option('#fCat', ''); ad.wait_for_timeout(400)
    row = ad.locator('#rows tr', has_text='Editor test'); row.locator('select').select_option('In progress'); ad.locator('#rows .saved', has_text='Saved').first.wait_for()  # no eval: the private table's policy forbids it
    check('status change saved in the database', [r['status'] for r in rows() if r['source'] == 'TulCAD editor'] == ['In progress'])
    ad.select_option('#fStatus', 'In progress'); ad.wait_for_timeout(500)
    check('filter by status: In progress', ad.locator('#rows tr').count() == 1 and 'Editor test' in ad.inner_text('#rows'))
    ad.select_option('#fStatus', 'New'); ad.wait_for_timeout(500)
    check('filter by status: New', ad.locator('#rows tr').count() == 2 and 'Editor test' not in ad.inner_text('#rows'))
    ad.reload(); ad.wait_for_selector('#table:visible')
    check('after reopening the table: status still In progress', ad.locator('#rows tr', has_text='Editor test').locator('select').input_value() == 'In progress')
    ad.locator('#rows tr', has_text='Website test').locator('select').select_option('Closed'); ad.wait_for_timeout(600)
    ad.reload(); ad.wait_for_selector('#table:visible')
    check('second change (Closed) persists too', ad.locator('#rows tr', has_text='Website test').locator('select').input_value() == 'Closed' and 'Closed 1' in ad.inner_text('#counts').replace('\n', ' '))
    # change the key
    ad.click('#rekey'); ad.click('#rekeyYes'); ad.wait_for_selector('#newkey code')
    new = ad.inner_text('#newkey code')
    check('key change: old key refused, new key works', api.get(B + '/api/feedback/admin/items', headers={'authorization': 'Bearer ' + KEY}).status == 401
          and api.get(B + '/api/feedback/admin/items', headers={'authorization': 'Bearer ' + new}).status == 200 and len(new) >= 40)
    check('only the hash of the key is stored', sql("SELECT key_hash FROM staff_keys")[0]['key_hash'] == hashlib.sha256(new.encode()).hexdigest())
    ad.click('#refresh'); ad.wait_for_timeout(400)
    check('this device stays signed in with the new key', ad.locator('#rows tr').count() == 3)
    ad.click('#signout'); ad.wait_for_selector('#signin:visible')
    ad.reload(); ad.wait_for_timeout(400)
    check('sign out forgets the key on this device', ad.locator('#signin').is_visible() and ad.locator('#rows tr').count() == 0)
    check('no script errors on the table page', not aerrs, aerrs)

    # one visitor sending many messages: 6 new ones in 10 minutes, then refused; 3 were used above
    sql("DELETE FROM feedback")
    codes = [post({'id': UID % (100 + i), 'category': 'other', 'message': 'many %d' % i, 'source': 'website'}).status for i in range(8)]
    check('one visitor: 6 messages in 10 minutes, then 429', codes == [200] * 3 + [429] * 5 and len(rows()) == 3, codes)
    r = post({'id': UID % 100, 'category': 'other', 'message': 'many 0, sent again', 'source': 'website'})
    check('a retry of a saved form is never refused by the limit', r.status == 200 and len(rows()) == 3)
    sql("DELETE FROM feedback")
    b.close()

print('\n%d of %d checks passed' % (sum(results), len(results)))
sys.exit(0 if all(results) else 1)
