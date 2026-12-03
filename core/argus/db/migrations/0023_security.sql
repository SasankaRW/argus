-- Argus Sentry: the latest report from each machine's argus-sentry, keyed by the worker that relayed it.
CREATE TABLE security_reports (
  machine   TEXT PRIMARY KEY,   -- the relaying worker's id (pc, laptop)
  host      TEXT NOT NULL,      -- the machine's own name, from the report
  at        REAL NOT NULL,      -- when the sentry took it
  received  REAL NOT NULL,      -- when argusd got it
  report    TEXT NOT NULL       -- sentry.report.v1, as JSON
);
