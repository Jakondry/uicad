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

## Bank cards (Halyk ePay)

The order page has "Pay by card". The Worker gets a payment token from ePay (`POST .../oauth2/token`) with a new 10-digit invoice
number (order number + attempt) and a secret for that invoice, the page calls `halyk.pay()` from the bank's library, and the bank sends
`POST /api/epay/postlink`. The notification is accepted only with that secret; the Worker also asks
`GET .../check-status/payment/transaction/<invoice>` and refuses a payment the bank does not confirm. A lost notification is recovered
by `POST /api/orders/<id>/card-check`, which the order page calls after the customer returns.

- Test mode uses the test merchant published in Halyk's documentation. Live needs `EPAY_CLIENT_ID`, `EPAY_TERMINAL_ID` and the secret `EPAY_CLIENT_SECRET`.
- Either payment method alone is enough to open the checkout in live mode.
- `tests/mock_epay.py` plays the bank in local tests, because the real test servers cannot be reached from the build sandbox.
- A card payment counts only with the bank status `CHARGE`, in tenge, for the order amount. `AUTH` (an amount held on
  the card) counts only with `EPAY_PAID_ON_AUTH` = `on`; ask Halyk which status the terminal ends in before using it.
- In live mode the bank's own status check must confirm the payment; a notification alone (believed on the invoice
  secret only) leaves the order waiting, and the order page's check settles it when the bank answers.
  `EPAY_REQUIRE_STATUS` = `on` applies the same rule in test mode (used by `tests/payments_test.py`).
- Preview deployments run with `PAYMENT_MODE` = `off`: their …workers.dev addresses are public, and test mode would hand
  out the Pro file after a simulated payment. Put the preview addresses behind Cloudflare Access before switching a
  preview to `test`.
- `tests/payments_test.py`: 11 checks of these rules against the mock bank (start line in the file).
