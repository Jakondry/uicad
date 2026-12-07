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
- `tools/make_headers.py`: writes `_headers` (security headers for static pages, Content-Security-Policy in report-only
  mode). `--enforce` switches the policy from reporting to blocking.

## Tests

    npx wrangler dev --local --port 8787          (repository root, another terminal)
    python3 tests/feedback_test.py                 the feedback form, API and private table
    python3 tests/hardening_test.py                recovery copies, outbound requests, file import, CSV, headers

Both use synthetic data and local addresses only. `hardening_test.py` also runs the build of commit 3d582c9 (before the
changes) to show the earlier behaviour and to check that its recovery copies still restore.
