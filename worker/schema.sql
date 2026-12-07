-- Feedback from uiproject.kz and UI-CAD Online. The Worker creates these tables itself on first use.
CREATE TABLE IF NOT EXISTS feedback (
  id TEXT PRIMARY KEY,            -- made in the visitor's browser; a retry of the same form reuses it
  created_at TEXT NOT NULL,       -- submission date, UTC
  source TEXT NOT NULL,           -- 'Website' or 'UI-CAD editor'
  app_version TEXT,               -- editor build, when sent from the editor
  category TEXT NOT NULL,         -- 'Report a problem', 'Suggest an improvement', 'Other'
  message TEXT NOT NULL,
  email TEXT,                     -- optional
  status TEXT NOT NULL DEFAULT 'New',  -- 'New', 'In progress', 'Closed'
  updated_at TEXT                 -- last status change
);
CREATE INDEX IF NOT EXISTS feedback_created ON feedback(created_at);
-- People allowed to read the table. Only the SHA-256 of each access key is kept.
CREATE TABLE IF NOT EXISTS staff_keys (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL,
  key_hash TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);
