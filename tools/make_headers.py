#!/usr/bin/env python3
"""Writes the `_headers` file: the response headers Cloudflare adds to every static page of the site.

Run it LAST, after every change to an HTML page and after every new editor build:

    python3 tools/patch_undo_step.py && python3 tools/patch_hardening.py && python3 tools/patch_phone_open.py && python3 tools/patch_online_all_features.py && python3 tools/patch_polyline_area.py && python3 tools/patch_esc_keeps_drawing.py && python3 tools/patch_tulcad_name.py && python3 tools/add_feedback.py YYYY-MM-DD && python3 tools/make_headers.py

The Content-Security-Policy names each inline script by its SHA-256, so a page whose script changed and whose
hash was not regenerated would be reported (report-only mode) or blocked (once enforced). The policy is sent as
Content-Security-Policy-Report-Only: the browser reports what it WOULD block and blocks nothing. To enforce it,
run this script with --enforce after a release has run without reports (tests/hardening_test.py headers).

/api/* answers come from the Worker, which sets its own headers (worker/feedback.js); `_headers` does not apply there.

no-transform on the editor page and the private table: Cloudflare adds its Web Analytics script (static.cloudflareinsights.com/beacon.min.js)
to every HTML page of a proxied site when "automatic setup" is on, and it was found on all pages of uiproject.kz on 8 Dec 2026. Cloudflare
documents that a page sent with "Cache-Control: public, no-transform" is not modified. The sure way is the dashboard: Web Analytics >
Manage site > Disable, or a rule that excludes /cad/app/* and /admin/*. If analytics stays on for the other pages, add
https://static.cloudflareinsights.com to script-src of the site policy below before enforcing it.
"""
import base64, hashlib, pathlib, re, sys

root = pathlib.Path(__file__).resolve().parent.parent
enforce = '--enforce' in sys.argv
CSP = 'Content-Security-Policy' if enforce else 'Content-Security-Policy-Report-Only'
INLINE = re.compile(r'<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>', re.S | re.I)


def hashes(*pages):
    out = []
    for p in pages:
        html = (root / p).read_text(encoding='utf-8')
        if re.search(r'<[^>]+\son[a-z]+\s*=\s*["\']', html): sys.exit(f'{p}: an inline event handler (on...=) would be blocked by the policy; move it into a script')
        for m in INLINE.finditer(html):
            if m.group(1).strip():
                h = "'sha256-" + base64.b64encode(hashlib.sha256(m.group(1).encode('utf-8')).digest()).decode() + "'"
                if h not in out: out.append(h)
    return out


site = hashes('index.html', 'cad/index.html', 'cad/about.html', 'feedback/index.html', 'admin/feedback/index.html')
admin = hashes('admin/feedback/index.html')
editor = hashes('cad/app/index.html')
if len(editor) != 2: sys.exit(f'cad/app/index.html: expected 2 inline scripts (core and application), found {len(editor)}')

site_csp = ("default-src 'none'; script-src 'self' " + ' '.join(site) + "; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
            "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
# The editor: its two inline scripts, its own files (DWG converter, PDF.js), WebAssembly for the DWG converter, and workers made
# from its own code (blob:). No other host for anything. Pictures are drawn on the canvas from files the user picked.
editor_csp = ("default-src 'none'; script-src 'self' 'wasm-unsafe-eval' " + ' '.join(editor) + "; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
              "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")

# The private feedback table holds the owner's access key, so its policy is enforced in both modes: only its own
# script runs, it talks only to this site, and nothing may frame it. A script added by anyone else (an injected
# analytics beacon included) is blocked there.
admin_csp = ("default-src 'none'; script-src " + ' '.join(admin) + "; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
             "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")

text = f"""# Written by tools/make_headers.py - do not edit by hand; run the script again after a page or the editor changes.
# Cloudflare applies these to static pages. Answers of /api/* get their headers in worker/feedback.js.

/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin
  Cross-Origin-Opener-Policy: same-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), hid=(), display-capture=(), browsing-topics=()
  Strict-Transport-Security: max-age=15552000
  {CSP}: {site_csp}

/cad/app/*
  ! Referrer-Policy
  Referrer-Policy: no-referrer
  ! {CSP}
  {CSP}: {editor_csp}

/cad/app/
  ! Cache-Control
  Cache-Control: public, max-age=0, must-revalidate, no-transform

/admin/*
  ! Cache-Control
  Cache-Control: no-store, no-transform
  X-Robots-Tag: noindex, nofollow
  ! Referrer-Policy
  Referrer-Policy: no-referrer
  ! Content-Security-Policy-Report-Only
  ! Content-Security-Policy
  Content-Security-Policy: {admin_csp}
"""
(root / '_headers').write_text(text, encoding='utf-8', newline='')
print(f'_headers written ({CSP}): {len(site)} script hash(es) for the site pages, {len(editor)} for the editor')
