"""Argus Sentry: what Argus and its machines reach and expose, how risky it is, and fixes after your approval.

audit    - what each plugin reached (and tried to), from the http.request / http.refused events ctx.http records.
store    - the latest report from each machine's argus-sentry.
risk     - findings from a report and the rules in rules.yaml.
selfcheck - checks that Argus itself isn't the risk.

Design: docs/superpowers/specs/2026-12-03-argus-sentry-design.md.
"""
