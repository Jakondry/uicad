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
a new build to `cad/app/` and before `tools/add_feedback.py`. A script does nothing when the build already has the fix.

- `python3 tools/patch_undo_step.py` (7 Dec 2026): Undo during a running command takes back the last step of that
  command (the last polyline point, line segment, copy or picked object) instead of the last change of the drawing.
- Tests: `npx wrangler dev --local --port 8787`, then `python3 tests/feedback_test.py`.
