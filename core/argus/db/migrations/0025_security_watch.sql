-- Argus Sentry: what is normal on each machine (learned baselines), the starts of connections (for beaconing) and
-- the answers of known-flaw lookups (kept a day). These tables are baselines and caches, not findings: findings live in security_findings (0024).

-- Things seen per machine: kind is dest (program|remote address), port (proto:port) or device (MAC, else address).
CREATE TABLE security_seen (
  machine    TEXT NOT NULL,
  kind       TEXT NOT NULL,
  key        TEXT NOT NULL,
  first_seen REAL NOT NULL,
  last_seen  REAL NOT NULL,
  PRIMARY KEY (machine, kind, key)
);

-- When learning began for each machine and kind; a thing first seen after the learning window is "new".
CREATE TABLE security_learning (
  machine TEXT NOT NULL,
  kind    TEXT NOT NULL,
  started REAL NOT NULL,
  PRIMARY KEY (machine, kind)
);

-- The connections open in a machine's last report, to tell a connection that just started from one still open.
CREATE TABLE security_flow_open (
  machine TEXT NOT NULL,
  program TEXT NOT NULL,
  dest    TEXT NOT NULL,
  PRIMARY KEY (machine, program, dest)
);

-- When connections from a program to a destination started (the beaconing check reads these; kept 2 days).
CREATE TABLE security_flow_starts (
  machine TEXT NOT NULL,
  program TEXT NOT NULL,
  dest    TEXT NOT NULL,
  at      REAL NOT NULL
);
CREATE INDEX security_flow_starts_idx ON security_flow_starts (machine, program, dest, at);

-- OSV.dev answers per package and version, kept a day.
CREATE TABLE security_osv_cache (
  key    TEXT PRIMARY KEY,   -- ecosystem|name|version
  at     REAL NOT NULL,
  result TEXT NOT NULL       -- JSON list of {id, summary}
);
