// Argus Sentry in Helios (approved preview 2026-12-03, docs/superpowers/specs/2026-12-03-argus-sentry-design.md):
// what the Security page shows, as plain functions so they are tested without a browser.

export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type Exposure = "all" | "lan" | "tailnet" | "virtual" | "local";

export interface Check { check: string; ok: boolean | null; detail: string }
export interface Finding {
  id: string; rule: string; machine: string; severity: Severity; title: string; why: string; fix_hint: string;
  evidence: { port?: number; proto?: string; addr?: string; program?: string; exposure?: Exposure };
}
export interface Machine {
  machine: string; host: string; os: string; sentry: string; received: number; silent: boolean;
  listening: number; connections: number; firewall: { enabled?: boolean | null; profiles?: Record<string, boolean>; source?: string };
  errors: string[];
}
export interface Findings { selfcheck: Check[]; findings: Finding[]; machines: Machine[] }
export interface PortRow { port: number; proto: string; exposure: Exposure; program: string; name: string }
export interface PluginHost { host: string; calls: number; refused: number; errors: number; bytes: number; last: number; allowed: boolean }
export interface PluginTraffic { plugin: string; may: string[]; hosts: PluginHost[]; refused: number; calls: number }

export const SEVERITIES: Severity[] = ["critical", "high", "medium", "low", "info"];

export const SEVERITY_LABEL: Record<Severity, string> = {
  critical: "Critical", high: "High", medium: "Medium", low: "Low", info: "Info",
};

export const EXPOSURE_LABEL: Record<Exposure, string> = {
  all: "every network", lan: "home network", tailnet: "tailnet", virtual: "virtual", local: "this machine only",
};

/** How many findings of each severity. */
export function counts(fs: Finding[]): Record<Severity, number> {
  const c: Record<Severity, number> = { critical: 0, high: 0, medium: 0, low: 0, info: 0 };
  for (const f of fs) c[f.severity] = (c[f.severity] ?? 0) + 1;
  return c;
}

/** The status pill: what needs a look (critical, high, medium and a failing self-check), as one line and a tone. */
export function status(d: Findings | null): { text: string; tone: "ok" | "warn" | "bad" | "idle" } {
  if (!d) return { text: "Loading", tone: "idle" };
  if (!d.machines.length) return { text: "No sentry installed yet", tone: "idle" };
  const c = counts(d.findings);
  const failed = d.selfcheck.filter((x) => x.ok === false).length;
  const look = c.critical + c.high + c.medium + failed;
  if (look === 0) return { text: "All clear", tone: "ok" };
  const tone = c.critical || failed ? "bad" : "warn";
  return { text: look === 1 ? "1 thing to look at" : `${look} things to look at`, tone };
}

/** The summary under "To look at": "3 high · 2 medium · 6 low" (zeros and info left out). */
export function summary(fs: Finding[]): string {
  const c = counts(fs);
  const parts = (["critical", "high", "medium", "low"] as Severity[]).filter((s) => c[s]).map((s) => `${c[s]} ${s}`);
  return parts.join(" · ") || "nothing to look at";
}

/** The findings shown at first (everything but info, at most `n`), and how many of each were held back. */
export function firstFindings(fs: Finding[], n = 6): { shown: Finding[]; more: string } {
  const serious = fs.filter((f) => f.severity !== "info");
  const shown = serious.slice(0, n);
  const rest = fs.filter((f) => !shown.includes(f));
  if (!rest.length) return { shown, more: "" };
  const c = counts(rest);
  const bits = (SEVERITIES).filter((s) => c[s]).map((s) => `${c[s]} ${s === "info" ? "information" : s}`);
  return { shown, more: `Show ${bits.join(", ")}` };
}

/** The line under a finding's title: "PC · tcp 3389 · svchost · 0.0.0.0". */
export function evidenceLine(f: Finding, machineName: (m: string) => string): string {
  const e = f.evidence;
  return [machineName(f.machine), e.port ? `${e.proto ?? "tcp"} ${e.port}` : "", e.program ?? "", e.addr ?? ""]
    .filter(Boolean).join(" · ");
}

/** A machine's display name: the worker id as people say it. */
export function machineName(m: string): string {
  return ({ pc: "PC", laptop: "Calypso" } as Record<string, string>)[m] ?? m.charAt(0).toUpperCase() + m.slice(1);
}

/** A plugin's line of hosts: "gmail.googleapis.com 412 · oauth2.googleapis.com 9" (most used first, at most 4). */
export function hostsLine(p: PluginTraffic): string {
  const reached = p.hosts.filter((h) => h.calls > 0).slice(0, 4).map((h) => `${h.host} ${h.calls}`);
  const tried = p.hosts.filter((h) => h.refused > 0).map((h) => h.host);
  const head = p.may.includes("*") ? ["any public site"] : [];
  const line = [...head, ...reached].join(" · ");
  return tried.length ? `${line ? line + " · " : ""}tried ${tried.join(", ")} (not in its manifest)` : line || "nothing yet";
}

/** The firewall in a few words. */
export function firewallLine(fw: Machine["firewall"]): string {
  if (fw.enabled == null) return "firewall unknown";
  const profiles = Object.entries(fw.profiles ?? {});
  if (fw.enabled) return profiles.length > 1 ? "firewall on (all profiles)" : "firewall on";
  const off = profiles.filter(([, on]) => !on).map(([p]) => p);
  return `firewall off${off.length ? ` (${off.join(", ")})` : ""}`;
}

/** Every port, grouped by who can reach it, widest first; empty groups left out. */
export const EXPOSURE_ORDER: Exposure[] = ["all", "lan", "tailnet", "virtual", "local"];
export const GROUP_TITLE: Record<Exposure, string> = {
  all: "Open to every network", lan: "Open to the home network", tailnet: "Only on your tailnet",
  virtual: "Only on virtual networks (WSL, Docker)", local: "Only this machine",
};
export function portGroups(rows: PortRow[]): { exposure: Exposure; title: string; rows: PortRow[] }[] {
  return EXPOSURE_ORDER.map((e) => ({ exposure: e, title: GROUP_TITLE[e], rows: rows.filter((r) => r.exposure === e) }))
    .filter((g) => g.rows.length > 0);
}
