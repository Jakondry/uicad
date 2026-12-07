# uiproject.kz

Static site plus one small Worker. Cloudflare builds and deploys every push to `main` (`wrangler.jsonc`).

## Send feedback

- `feedback.js`: the form. `feedback/index.html` shows it as a page (footer link "Send feedback" on every page);
  the editor loads the same script, which adds a "Send feedback" button after "Help" and opens the form as a dialog.
- `worker/feedback.js`: `POST /api/feedback` saves a submission; `/api/feedback/admin/*` is for staff with an access key.
- Table `feedback` in the D1 database `uicad-orders` (`worker/schema.sql`). Only the form fields, the source and the
  editor version are stored.
- `admin/feedback/index.html`: the private table (filters, status). It shows nothing without the access key.
- After copying a new editor build to `cad/app/`, run `python3 tools/add_feedback.py YYYY-MM-DD` (build date).
  It adds the one line that loads `feedback.js`.

## Editor fixes made on the built file

The editor source lives outside this repository. Until a fix below is in that source, run its script after copying
a new build to `cad/app/`. A script does nothing when the build already has the fix. Order, every time:

    python3 tools/patch_undo_step.py
    python3 tools/patch_hardening.py
    python3 tools/add_feedback.py YYYY-MM-DD      (build date)
    python3 tools/make_headers.py                 (always last: it hashes the page scripts)

- `tools/patch_undo_step.py` (7 Dec 2026): Undo during a running command takes back the last step of that
  command (the last polyline point, line segment, copy or picked object) instead of the last change of the drawing.
- `tools/patch_hardening.py` (8 Dec 2026): recovery copies are offered, not shown (Restore, Start blank, Delete; a copy of
  unsaved work is never overwritten by another drawing; "Recovery copy" button to switch them off or delete them);
  fonts from `cad/app/fonts/` instead of Google Fonts; every drawing from outside is checked before it replaces the one
  on screen, with size limits; text from files is always written as text; PDF.js is called with `isEvalSupported:false`
  (CVE-2024-4367); formula-like text in CSV cells gets a leading apostrophe. The script's header lists everything.
- `tools/make_headers.py`: writes `_headers`. Run it after every change to a page or the editor.

## What gets published (checked before every deploy)

The site is published from the repository root, minus what `.assetsignore` hides. `tools/check_publish.mjs` runs
before every deploy and preview upload (`build` in `wrangler.jsonc`) and stops the build when:

- a file would be published that `tools/publish-allowlist.txt` does not name, or a required file is missing;
- a published file carries a source map, a private key, a licence file or an environment file;
- `cad/app/index.html` contains Pro-only, payment or licence code (only the `pub/` build of the editor goes there);
- an inline script of a published page is not named by its hash in `_headers` (run `python3 tools/make_headers.py`).

Adding a page or a tool: add its files to `tools/publish-allowlist.txt`. Run `node tools/check_publish.mjs` by hand
at any time; it only reads files. A failed check leaves the live site on the previous release.

## Response headers and limits

- `_headers` (written by `tools/make_headers.py`): `nosniff`, no framing, referrer and permissions policy, HSTS on every
  page. The private table has an enforced Content-Security-Policy that allows only its own script, and is `no-store`
  and `noindex`. Every other page has a Content-Security-Policy in report-only mode: the browser reports what it would
  block and blocks nothing. After a release without reports, `python3 tools/make_headers.py --enforce`.
  The editor page and the private table are sent with `no-transform`, so Cloudflare does not add its analytics script.
- `worker/feedback.js`: limits per network (an IPv4 address or an IPv6 /64). Counted by Cloudflare, nothing stored:
  20 readable forms a minute (`FEEDBACK_BURST`) and 60 requests a minute to the staff addresses (`ADMIN_TRIES`).
  As before: 6 new messages in 10 minutes per network (in memory) and 60 new messages an hour for all visitors.
  People in one office share one network, so the 7th new message from the same office within 10 minutes is asked
  to try again a few minutes later; the typed text stays in the form. A request body is read with a byte limit.
- Rolling back a release: Cloudflare dashboard, Workers & Pages, `uicad`, Deployments, "Rollback" on the previous
  version; or `git revert` the commit on `main` and push.

## Tests

Each on a freshly started `npx wrangler dev --local --port 8787` (the limits count per minute):

    python3 tests/api_limits_test.py               allow-listed files, headers, per-minute limits (20 checks, no browser)
    python3 tests/feedback_test.py                 the feedback form, API and private table (90 checks, Chrome)
    python3 tests/hardening_test.py                recovery copies, outbound requests, file import, CSV, headers (Chrome)

All use synthetic data and local addresses only. `hardening_test.py` also runs the build of commit 3d582c9 (before the
changes) to show the earlier behaviour and to check that its recovery copies still restore.
