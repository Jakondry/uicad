-- Orders and Kaspi confirmations for UI-CAD Pro. The Worker also creates these tables itself on first use.
CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY,
  account TEXT NOT NULL UNIQUE,          -- order number the customer pays against in Kaspi
  token TEXT NOT NULL,                   -- secret part of the customer's order link
  name TEXT NOT NULL,
  email TEXT NOT NULL,
  amount_kzt INTEGER NOT NULL,
  price_usd TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending', -- pending | paid | cancelled
  created_at TEXT NOT NULL,
  paid_at TEXT,
  kaspi_txn_id TEXT UNIQUE,
  kaspi_txn_date TEXT,
  renew_of TEXT,                         -- licence id being renewed, if any
  licence_id TEXT,
  licence TEXT,                          -- the signed .lic file text
  issued TEXT,
  expires TEXT,
  test INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS orders_licence ON orders(licence_id);
CREATE TABLE IF NOT EXISTS kaspi_txns (
  prv_txn INTEGER PRIMARY KEY AUTOINCREMENT,
  txn_id TEXT NOT NULL UNIQUE,
  account TEXT NOT NULL,
  sum TEXT NOT NULL,
  txn_date TEXT,
  response TEXT NOT NULL,
  repeats INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
