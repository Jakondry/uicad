# uiproject.kz

Static site for uiproject.kz with UI-CAD in two editions, plus a small Cloudflare Worker that takes orders for UI-CAD Pro.

| Path | What it is |
|---|---|
| `index.html`, `site.css`, `cad/` | The public site. `cad/app/` is the shared editor and is UI-CAD Online as it is. |
| `cad/buy/`, `cad/order/` | Checkout page and order page (payment instructions, confirmation, receipt, downloads). |
| `editions/` | What turns the shared editor into UI-CAD Pro: `pro-edition.js`, `pro-edition.css`, `public-key.json`. |
| `tools/build_pro.py` | Builds `_pro/ui-cad-pro.dat` (served as `UI-CAD-Pro.html` to paid orders only). Run after every change in `cad/app/`. |
| `tools/keygen.html` | Makes the licence signing key pair. Open it from disk. |
| `worker/` | Orders, Kaspi check/pay endpoint, licence signing, gated downloads. D1 database `uicad-orders`. |
| `tests/acceptance.py` | The acceptance checks. Needs `npx wrangler dev --local --port 8787 --var PAYMENT_MODE:test`. |

## One editor, two editions

Never edit the editor separately for Pro. Change `cad/app/` (the build from the UI-CAD source), then run
`python3 tools/build_pro.py`. The script stops with an error if the editor no longer has the functions the
Pro layer hooks into (`start`, `commit`, `load`, `plotSheet`, `addLayout`, `openPlot`, `restore`).

## Payment modes (`PAYMENT_MODE`)

- `off` (default in `wrangler.jsonc`): checkout closed, no order can be created.
- `test`: Kaspi is simulated, licences are signed with the public TEST key in `worker/test-key.js` and work only in a test build.
- `live`: real Kaspi confirmations. Opens only when the secrets and variables listed in `wrangler.jsonc` are set and `editions/public-key.json` is not the TEST key.

Kaspi calls `GET /api/kaspi/<KASPI_PATH_SECRET>?command=check|pay&txn_id=&account=&sum=&txn_date=` from 194.187.247.152 and gets JSON
(`txn_id`, `prv_txn_id`, `result`, `sum`, `comment`). `account` is the 8-digit order number. Results: 0 ok, 1 not found, 2 cancelled, 3 already paid, 5 error.
A repeated `pay` with the same `txn_id` gets the stored first answer.
