-- Argus Sentry: findings that live on between reports (open, gone, dismissed), with a plain explanation.
CREATE TABLE security_findings (
  key           TEXT PRIMARY KEY,   -- machine:rule:proto:port (or machine:firewall-off): the same risk is the same row
  machine       TEXT NOT NULL,      -- the relaying worker's id (pc, laptop)
  rule          TEXT NOT NULL,      -- the rules.yaml rule that matched
  severity      TEXT NOT NULL,      -- from the rule, never from a model
  title         TEXT NOT NULL,
  why           TEXT NOT NULL,      -- the rule's own explanation
  fix_hint      TEXT NOT NULL,      -- the rule's own suggested fix
  evidence      TEXT NOT NULL,      -- JSON: port, program, exposure...
  state         TEXT NOT NULL DEFAULT 'open',  -- open, gone (not in the latest report) or dismissed (you said so)
  first_seen    REAL NOT NULL,
  last_seen     REAL NOT NULL,
  gone_at       REAL,
  dismissed_at  REAL,
  explanation   TEXT,               -- the local model's one or two sentences (NULL: the rule's text is used)
  suggested_fix TEXT,               -- the local model's fix in plain words
  explained_at  REAL
);
CREATE INDEX security_findings_state ON security_findings (state, machine);
