#!/usr/bin/env python3
"""Build UI-CAD Pro from the shared editor.

The editor in cad/app/ is the single source for both editions:
  UI-CAD Online  = cad/app/index.html as it is (free, in the browser)
  UI-CAD Pro     = the same file with its three helper files inlined (so it runs from disk with no
                   network), plus editions/pro-edition.js and the public licence key.
Run this after every change to cad/app/. Output: _pro/ui-cad-pro.dat, which the Worker gives out as
UI-CAD-Pro.html to paid orders only.  Usage: python3 tools/build_pro.py [--key public-key.json] [--out file]
"""
import argparse, base64, gzip, json, pathlib, re, sys

root = pathlib.Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument('--key', default=str(root / 'editions' / 'public-key.json'))
ap.add_argument('--out', default=str(root / '_pro' / 'ui-cad-pro.dat'))
ap.add_argument('--buy', default='https://uiproject.kz/cad/buy/')
a = ap.parse_args()

app = root / 'cad' / 'app'
html = (app / 'index.html').read_text(encoding='utf-8')
bridge = (app / 'dwgbridge-data.js').read_text(encoding='utf-8').strip()
gz = lambda p: base64.b64encode(gzip.compress((app / p).read_bytes(), 9, mtime=0)).decode()
key = json.loads(pathlib.Path(a.key).read_text(encoding='utf-8'))
edition_js = (root / 'editions' / 'pro-edition.js').read_text(encoding='utf-8')
edition_css = (root / 'editions' / 'pro-edition.css').read_text(encoding='utf-8')

def need(cond, what):
    if not cond:
        sys.exit('build_pro: the editor build changed and the Pro edition no longer fits: ' + what)

# the edition layer relies on these names of the shared editor
for fn in ['start', 'commit', 'load', 'plotSheet', 'addLayout', 'openPlot', 'restore', 'log', 'closePops', 'endTool', 'renderProps', 'syncName']:
    need(re.search(r'\bfunction ' + fn + r'\(', html), 'function ' + fn + '() not found')
need(re.search(r'\bconst TOOLS=\{', html) and re.search(r'\blet [^;\n]*\bhi\b', html) and 'hist' in html, 'TOOLS, hist or hi not found')
need(html.count('<script id="coreJs">') == 1 and html.count('</body>') == 1, 'page structure')
need('window.DWGBRIDGE_GZ_B64' in html and 'window.PDFJS_GZ' in html, 'inlined helper files are no longer supported by the editor')
for name, s in [('bridge', bridge), ('edition', edition_js)]:
    need('</script' not in s.lower(), name + ' script contains a closing script tag')
need(key.get('jwk', {}).get('crv') == 'P-256', 'public key must be an ECDSA P-256 key')

# 1. no network: inline the DWG engine and PDF.js, drop the web fonts
html = '\n'.join(l for l in html.split('\n') if 'fonts.googleapis.com' not in l and 'fonts.gstatic.com' not in l)
inline = ('<script>' + bridge + '</script>\n'
          '<script>window.PDFJS_GZ={lib:"' + gz('pdf.min.js') + '",worker:"' + gz('pdf.worker.min.js') + '"};</script>\n')
html = html.replace('<script id="coreJs">', inline + '<script id="coreJs">')
# 2. the edition layer, after the editor
cfg = {'name': 'pro', 'buy': a.buy, 'key': {'jwk': key['jwk'], 'test': bool(key.get('test'))}}
tail = ('<style id="proCss">\n' + edition_css + '</style>\n'
        '<script>window.UICAD_EDITION=' + json.dumps(cfg, separators=(',', ':')) + ';</script>\n'
        '<script id="proEdition">\n' + edition_js + '</script>\n')
html = html.replace('</body>', tail + '</body>')
html = re.sub(r'<title>[^<]*</title>', '<title>UI-CAD Pro</title>', html, count=1)

out = pathlib.Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html, encoding='utf-8')
print('UI-CAD Pro: %s, %.2f MB, %s key' % (out, out.stat().st_size / 1e6, 'TEST' if key.get('test') else 'live'))
