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

## What gets published (checked before every deploy)

The site is published from the repository root, minus what `.assetsignore` hides. `tools/check_publish.mjs` runs
before every deploy and preview upload (`build` in `wrangler.jsonc`) and stops the build when:

- a file would be published that `tools/publish-allowlist.txt` does not name, or a required file is missing;
- a published file carries a source map, a private key, a licence file or an environment file;
- `cad/app/index.html` contains Pro-only, payment or licence code (only the `pub/` build of the editor goes there);
- the script of the private feedback table no longer matches its hash in `_headers`.

Adding a page or a tool: add its files to `tools/publish-allowlist.txt`. Run `node tools/check_publish.mjs` by hand
at any time; it only reads files. A failed check leaves the live site on the previous release.

## Response headers and limits

- `_headers`: `nosniff`, referrer policy, no framing by other sites and a permissions policy on every page; the
  private table is also `no-store`, `noindex` and has a Content-Security-Policy that allows only its own script.
- `worker/feedback.js`: limits per network (an IPv4 address or an IPv6 /64). Counted by Cloudflare, nothing stored:
  20 readable forms a minute (`FEEDBACK_BURST`) and 60 requests a minute to the staff addresses (`ADMIN_TRIES`).
  As before: 6 new messages in 10 minutes per network (in memory) and 60 new messages an hour for all visitors.
  People in one office share one network, so the 7th new message from the same office within 10 minutes is asked
  to try again a few minutes later; the typed text stays in the form.
- Tests: on a freshly started `npx wrangler dev --local --port 8787`, run `python3 tests/api_limits_test.py`
  (20 checks, no browser) and, after a restart, `python3 tests/feedback_test.py` (90 checks, Chrome).
- Rolling back a release: Cloudflare dashboard, Workers & Pages, `uicad`, Deployments, "Rollback" on the previous
  version; or `git revert` the commit on `main` and push.

