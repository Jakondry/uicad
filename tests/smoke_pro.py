import sys, pathlib, json
from playwright.sync_api import sync_playwright
out=pathlib.Path(__file__).parent/'out'
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome",args=["--no-sandbox"])
    ctx=b.new_context(viewport={"width":1400,"height":850}); reqs=[]
    ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith(("file:","blob:","data:")) else (reqs.append(r.request.url), r.abort()))
    pg=ctx.new_page(); errs=[]; pg.on("pageerror",lambda e: errs.append(str(e)))
    pg.goto("file://"+str(out/'UI-CAD-Pro.html')); pg.wait_for_timeout(1200)
    print("title",pg.title(),"| secure",pg.evaluate("isSecureContext"),"| subtle",pg.evaluate("!!crypto.subtle"))
    print("state",pg.evaluate("UICAD_PRO.state().state"),"| chip:",pg.inner_text("#licChip"),"| dlg hidden:",pg.evaluate("document.getElementById('licDlg').hidden"))
    n0=pg.evaluate("S.ents.length")
    pg.evaluate("start('line')"); pg.wait_for_timeout(100); print("locked start line -> tool:",pg.evaluate("T&&T.name"))
    pg.evaluate("S.ents=S.ents.concat([mk('line',S.cur,{x1:0,y1:0,x2:10,y2:10})]);commit()"); print("locked commit reverted:",pg.evaluate("S.ents.length")==n0)
    pg.set_input_files("#licIn",str(out/'valid.lic')); pg.wait_for_timeout(500)
    print("after valid:",pg.evaluate("UICAD_PRO.state().state"),"|",pg.inner_text("#licChip"))
    pg.evaluate("document.getElementById('licDlg').hidden=true;start('line')"); print("tool:",pg.evaluate("T&&T.name"))
    pg.screenshot(path=str(out/'pro.png'))
    print("errors",errs,"network",reqs)
    b.close()
