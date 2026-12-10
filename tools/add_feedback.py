#!/usr/bin/env python3
"""Adds the "Send feedback" button to the UI-CAD editor.

Run after every time a new editor build is copied to cad/app/:

    python3 tools/add_feedback.py [YYYY-MM-DD]

It puts ONE line before </body> of cad/app/index.html, which loads the site's feedback.js. That script
adds the button after "Help" and opens the form as a dialog. The editor code itself is not changed.
The version sent with a report is the build date plus the first 8 characters of the SHA-256 of the
editor file as it was built (before this line was added), so a report can be matched to a build.
Running it twice is harmless: the old line is replaced.
"""
import hashlib, re, subprocess, sys, datetime, pathlib

root = pathlib.Path(__file__).resolve().parent.parent
page = root / 'cad' / 'app' / 'index.html'
html = page.read_text(encoding='utf-8')
html = re.sub(r'<script src="\.\./\.\./feedback\.js"[^>]*></script>\n?', '', html)  # the build without the line
if html.count('</body>') != 1: sys.exit('cad/app/index.html: expected exactly one </body>')
if 'id="bHelp"' not in html: sys.exit('cad/app/index.html: the Help button (id="bHelp") was not found; feedback.js puts the button after it')
digest = hashlib.sha256(html.encode('utf-8')).hexdigest()[:8]
if len(sys.argv) > 1: day = sys.argv[1]
else:
    try: day = subprocess.run(['git', 'log', '-1', '--format=%cs', '--', 'cad/app/index.html'], cwd=root, capture_output=True, text=True).stdout.strip()
    except Exception: day = ''
    day = day or datetime.date.today().isoformat()
if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', day): sys.exit('date must be YYYY-MM-DD')
edition = 'Online' if 'constFREE=true' in html.replace(' ', '') or '<span class="ed">Online</span>' in html else 'UI-CAD'   # the full build published as UI-CAD Online (tools/patch_online_all_features.py) is still Online
version = f'{edition} {day} ({digest})'
line = f'<script src="../../feedback.js" data-source="editor" data-version="{version}" data-after="#bHelp" defer></script>\n'
page.write_text(html.replace('</body>', line + '</body>'), encoding='utf-8', newline='')
print('cad/app/index.html: Send feedback added, version "%s"' % version)
