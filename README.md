# tulbar.com

The site is Tulbar, the 2D editor is TulCAD. Until 28 December 2026 they were UI Project (uiproject.kz) and UI-CAD; notes
below that are older than that use the old names. The Worker, the database and this repository keep the name `uicad`.

Static site plus one small Worker. Cloudflare builds and deploys every push to `main` (`wrangler.jsonc`).

## The move to tulbar.com

`OLD_SITE` in `wrangler.jsonc` decides what uiproject.kz does:

- `"keep"` (now): uiproject.kz shows the same site as tulbar.com. The pages name tulbar.com as their canonical address.
- `"redirect"`: uiproject.kz sends every page to the same page on tulbar.com with a 301. Set it after https://tulbar.com/ has
  been checked, and keep it for at least 180 days, better as long as the domain is paid for (Google's change-of-address rules).

Recovery copies are stored by the browser per address, so tulbar.com cannot see one made on uiproject.kz. After the switch
the editor therefore still opens at uiproject.kz/cad/app/: `cad/app/moved.js` sends a visitor without a copy on to tulbar.com,
and tells one with a copy to restore it, save it to a file and open that file at the new address. The Worker sends an empty
`moved.js` everywhere else. Do not remove tulbar.com, uiproject.kz or their www names from the Worker's custom domains.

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

The editor source lives outside this repository. Since 10 Dec 2026 the site publishes the FULL edition of the editor
for free (the `full/` folder of the editor's `build.py`: sheets, viewports, title blocks, PDF / Print), not `pub/`.
Copy the four files of `full/` to `cad/app/`; never the offline single file `UI-CAD-offline.html` or the Pro file.
Until a fix below is in that source, run its script after copying a new build to `cad/app/`. A script does nothing
when the build already has the fix. Order, every time:

    python3 tools/patch_undo_step.py
    python3 tools/patch_hardening.py
    python3 tools/patch_phone_open.py
    python3 tools/patch_online_all_features.py
    python3 tools/patch_polyline_area.py
    python3 tools/patch_esc_keeps_drawing.py
    python3 tools/patch_tulcad_name.py
    python3 tools/add_feedback.py YYYY-MM-DD      (build date)
    python3 tools/make_headers.py                 (always last: it hashes the page scripts)

- `tools/patch_undo_step.py` (7 Dec 2026): Undo during a running command takes back the last step of that
  command (the last polyline point, line segment, copy or picked object) instead of the last change of the drawing.
- `tools/patch_hardening.py` (8 Dec 2026): recovery copies are offered, not shown (Restore, Start blank, Delete; a copy of
  unsaved work is never overwritten by another drawing; "Recovery copy" button to switch them off or delete them);
  fonts from `cad/app/fonts/` instead of Google Fonts; every drawing from outside is checked before it replaces the one
  on screen, with size limits; text from files is always written as text; PDF.js is called with `isEvalSupported:false`
  (CVE-2024-4367); formula-like text in CSV cells gets a leading apostrophe. The script's header lists everything.
- `tools/patch_phone_open.py` (9 Dec 2026): DWG and DXF open from a phone. On Android, iPhone and iPad the Open file
  box lists every file (iOS greyed out .dwg/.dxf when the box asked for those extensions); a drawing picked in the
  Attach PDF / image box is opened as a drawing instead of being refused as "not a PDF, PNG or JPG file".
- `tools/patch_online_all_features.py` (10 Dec 2026): checks that the build is the full edition and puts the
  "Online" tag back beside the UI-CAD name (the full build leaves it out), so the editor looks as before with every
  feature free. No payment, subscription, licence key or account. The offline file and the Pro licence layer (branch
  `editions`) stay unpublished for a later paid release; `tools/check_publish.mjs` refuses them.
- `tools/patch_polyline_area.py` (21 Dec 2026): Properties shows the Area of every polyline with 3 or more vertices,
  not only of closed ones. An open polyline shows "Area (if closed)" (closed by a straight segment back to its first
  point, as the Area command and AutoCAD give it); one that ends on its first point shows "Area". Several selected
  objects show "Total area" beside "Total length". The CSV export is unchanged.
- `tools/patch_esc_keeps_drawing.py` (21 Dec 2026): Esc during the Polyline command ends it and keeps the polyline
  drawn so far (2 or more points) instead of throwing it away; the same for the Cancel button, the Select tool and
  starting another command. Undo takes it back in one step. Line segments were already kept.
- `tools/patch_tulcad_name.py` (28 Dec 2026): UI-CAD becomes TulCAD everywhere a user can read it, new tab icon, and the
  page loads `moved.js`. The file extension `.draftline` and the browser storage names stay, so old files and copies open.
- `tools/make_headers.py`: writes `_headers` (security headers for static pages, Content-Security-Policy in report-only
  mode). `--enforce` switches the policy from reporting to blocking.

## Tests

    npx wrangler dev --local --port 8787          (repository root, another terminal)
    python3 tests/feedback_test.py                 the feedback form, API and private table
    python3 tests/hardening_test.py                recovery copies, outbound requests, file import, CSV, headers
    python3 tests/publish_test.py                  what is served, the limits of the form and of the staff addresses
    python3 tests/phone_open_test.py               opening DWG/DXF as Android, iPhone, iPad and desktop (own server)
    python3 tests/free_all_features_test.py        a new visitor online: DWG/DXF, edit, save, sheets, PDF, print,
                                                   no payment or licence prompt; no offline use (own server; ezdxf,
                                                   pdfplumber)
    python3 tests/polyline_area_test.py            polyline Area in Properties: open, ending on the first point,
                                                   closed, several selected (own server)
    python3 tests/esc_keeps_drawing_test.py        Esc, Cancel or another command keep the lines and polylines
                                                   drawn so far (own server)
    python3 tests/moved_test.py                    the move: redirects, recovery copies at the old address (own servers)

Limits are counted per minute and per 10 minutes, so start `wrangler dev` again before each of the three scripts.
All use synthetic data and local addresses only. `hardening_test.py` also runs the build of commit 3d582c9 (before the
changes) to show the earlier behaviour and to check that its recovery copies still restore.

## What gets published (checked before every deploy)

The site is published from the repository root, minus what `.assetsignore` hides. `tools/check_publish.mjs` runs
before every deploy and preview upload (`build` in `wrangler.jsonc`) and stops the build when:

- a file would be published that `tools/publish-allowlist.txt` does not name, or a required file is missing;
- a published file carries a source map, a private key, a licence file or an environment file;
- `cad/app/index.html` contains payment or licence code, is the offline single file, is the reduced `pub/` build,
  lacks sheets or printing, or has lost the "Online" tag (only the `full/` build, patched as above, goes there);
- a published file is named like, links to, or switches on an offline copy of the editor (download, service worker,
  web app manifest);
- the script of the private feedback table is not named in the enforced policy for `/admin/*` in `_headers`
  (run `python3 tools/make_headers.py`).

Adding a page or a tool: add its files to `tools/publish-allowlist.txt`. Run `node tools/check_publish.mjs` by hand
at any time; it only reads files. A failed check leaves the live site on the previous release.

The deploy tool is pinned: `package.json` and `package-lock.json` name one wrangler version, so a build never picks
up a newer one by itself. To update it: change the version in `package.json`, run `npm install --package-lock-only`,
push to a branch and check that the Cloudflare build is green.

## Limits of the feedback API

Per network (an IPv4 address, or the /64 of an IPv6 address), counted by Cloudflare, nothing stored by the site:
20 readable forms a minute, retries included (`FB_BURST`, checked before the database), 10 new messages a minute
(`FB_RATE`), 60 requests a minute to the staff addresses (`ADMIN_RATE`). As before: 6 new messages in 10 minutes
per network (in memory) and 60 new messages an hour for all visitors together. People in one office share one
network: the 7th new message from the same office within 10 minutes is asked to try again a few minutes later,
and the typed text stays in the form.

## Preview addresses

`workers_dev` and `preview_urls` are off in `wrangler.jsonc`: the site answers on tulbar.com, uiproject.kz and
their www names only.
Branch builds still run (and run the publish check), but have no public address. To look at a branch before it is
merged, first protect the preview addresses with Cloudflare Access in the dashboard, then set `preview_urls` to true.

## Rolling back a release

Cloudflare dashboard, Workers & Pages, `uicad`, Deployments, "Rollback" on the previous version; or `git revert`
the commit on `main` and push.


## Search engines (8 Dec 2026)

- Site name: Tulbar. Product: TulCAD (`/cad/`). Titles, descriptions, canonicals and JSON-LD are in the page heads.
- `worker/routing.js` (the Worker runs first for every request): `www.tulbar.com` and `http://` go to
  `https://tulbar.com` with a 301, path and query kept; old WordPress addresses (`/wp-*`, `*.php`, `/feed/`,
  `/category/`, `/tag/`, `/author/`, `/page/N/`, `/YYYY/MM/`, `/?p=`, `/?page_id=` …) answer 410; the assets' 307 for
  `/cad`, `/index.html`, `/cad/about.html` becomes a 301. `/cad/app/` carries `X-Robots-Tag: noindex`.
- `sitemap.xml` lists the four public pages; `robots.txt` points to it. Add a new tool's page there.
- Link preview (LinkedIn and others): `/og-image.png`, 1200 x 630.
- Favicon: `/favicon.ico`, `/favicon.png` (512 px), `/favicon.svg`, `/apple-touch-icon.png`.
- Test: `node tests/seo_test.mjs`.
