#!/usr/bin/env python3
"""UI-CAD becomes TulCAD, and the editor loads moved.js (28 Dec 2026, the move from uiproject.kz to tulbar.com).

- Every visible "UI-CAD" in the editor becomes "TulCAD": tab title, top bar, help, messages, file type names, PDF producer.
- The tab icon becomes the Tulbar mark.
- cad/app/moved.js is loaded: at the old address it takes visitors to the new one (see the file).

Unchanged on purpose, so that existing files and recovery copies keep working: the file extension .draftline and its
content, the browser storage names (draftline, uicad.*), and objects copied from an editor that still says UI-CAD.

Run after all other patch_*.py scripts and BEFORE tools/add_feedback.py:

    python3 tools/patch_tulcad_name.py [path/to/index.html]

It does nothing when the page is already renamed, and writes nothing unless every replacement matches as expected.
"""
import pathlib, sys

page = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(__file__).resolve().parent.parent / 'cad' / 'app' / 'index.html'
html = page.read_text(encoding='utf-8')
if '<title>TulCAD</title>' in html:
    print(f'{page}: already named TulCAD, nothing to do')
    sys.exit(0)

CHANGES = [
    ('tab title', '<title>UI-CAD</title>', '<title>TulCAD</title>'),
    ('top bar', '<span class="brand">UI-<i>CAD</i>', '<span class="brand">Tul<i>CAD</i>'),
    ('tab icon', "%3Cpath d='M7 24 L16 8 L25 24 Z' fill='none' stroke='%23f2a33a' stroke-width='2.4' stroke-linejoin='round'/%3E",
     "%3Cpath d='M8 10 H24 M16 10 V19' fill='none' stroke='%23f2a33a' stroke-width='3.6' stroke-linecap='round'/%3E%3Crect x='14.2' y='22' width='3.6' height='3.6' fill='%233de0c5'/%3E"),
    ('clipboard', r'/^UI-CAD: \d+ objects ', r'/^(?:TulCAD|UI-\u0043AD): \d+ objects '),   # \u0043 is C: keeps the old name out of the next step
    ('moved.js', '</body>', '<script src="moved.js"></script>\n</body>'),
]
for name, old, new in CHANGES:
    n = html.count(old)
    if n != 1:
        sys.exit(f'{page}: "{name}" expected once, found {n} times; nothing was changed.')
    html = html.replace(old, new)
n = html.count('UI-CAD')
if n < 20:
    sys.exit(f'{page}: only {n} mentions of UI-CAD found; this is not the expected build. Nothing was changed.')
html = html.replace('UI-CAD', 'TulCAD')
page.write_text(html, encoding='utf-8', newline='')
print(f'{page}: patched ({", ".join(c[0] for c in CHANGES)}, {n} mentions of the name)')
