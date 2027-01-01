#!/usr/bin/env python3
"""UI-CAD Online with every feature, free (10 Dec 2026).

Since 10 Dec 2026 the site publishes the FULL edition of the editor (the `full/` folder of the editor's build.py:
sheets, viewports, title blocks, scaled printing and PDF export) instead of the `pub/` folder. There is no payment,
subscription, licence key or account anywhere in it. The offline single file (UI-CAD-offline.html) and the Pro
licence layer (branch `editions`) stay unpublished and unchanged for a later paid release.

This script makes the full build look like the Online editor people know: it puts the "Online" tag back beside the
UI-CAD name in the top bar (the full build leaves it out). Nothing else is changed.

Run after the full build is copied to cad/app/, after tools/patch_phone_open.py and BEFORE tools/add_feedback.py:

    python3 tools/patch_online_all_features.py [path/to/index.html]

It does nothing when the page already has the tag, and writes nothing unless every replacement matches exactly once.
It stops if the page is the free `pub/` build, which has no sheets or printing.
"""
import pathlib, sys

page = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / 'cad' / 'app' / 'index.html'
html = page.read_text(encoding='utf-8')

if 'const FREE=true;' in html or 'const FREE=false;' not in html:
    sys.exit(f'{page}: this is not the full edition (the line "const FREE=false;" is missing). Copy the full/ build, not pub/.')
for w in ('plotPdf', 'plotPrint', 'addLayout', 'plotDlg', 'bPlot'):
    if w not in html:
        sys.exit(f'{page}: the full edition is expected to contain {w}; nothing was changed.')

CHANGES = [
    ('Online tag',
     '<span class="brand">UI-<i>CAD</i></span>',
     '<span class="brand">UI-<i>CAD</i><span class="ed">Online</span></span>'),
]

if '<span class="ed">Online</span>' in html:   # also after tools/patch_tulcad_name.py
    print(f'{page}: already has every feature with the Online tag, nothing to do')
    sys.exit(0)
for name, old, new in CHANGES:
    n = html.count(old)
    if n != 1:
        sys.exit(f'{page}: "{name}" expected once, found {n} times; nothing was changed.')
    html = html.replace(old, new)
page.write_text(html, encoding='utf-8')
print(f'{page}: patched ({", ".join(n for n, _, _ in CHANGES)})')
