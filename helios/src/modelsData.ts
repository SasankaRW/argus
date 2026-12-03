// Helios > Models (preview approved 2026-12-03): your models and which models each kind of work uses.
// Pure helpers, so the page stays a thin view (tested in modelsData.test.ts).

export type SetupModel = { name: string; provider: "ollama" | "claude"; model: string | null; label: string; group: string | null;
  vision: boolean; added: boolean };
export type WorkRow = { work: string; label: string; kind: "default" | "ari" | "plugin"; about: string; default: string[];
  order: string[] | null; local_only: boolean };
export type Setup = { models: SetupModel[]; chain: string[]; work: WorkRow[] };
export type TierSnap = { tier: string; state: string; retry_after: number | null; calls: number; failures: number; last_error: string | null };
export type Pull = { job_id: string; name: string; tier: string | null; state: string; error: string | null;
  progress: { pct: number; done: number; total: number; status: string } | null };
export type OllamaList = { reachable: boolean; models: { name: string; size_gb: number; params?: string }[] };
export type Daily = { day: string; tier: string; n: number }[];

export type Kind = "local" | "claude" | "vision";
export const kindOf = (m: Pick<SetupModel, "provider" | "vision">): Kind => (m.vision ? "vision" : m.provider === "claude" ? "claude" : "local");
export const ROLE: Record<Kind, string> = { local: "Runs on your PC", claude: "Cloud helper", vision: "Reads the screen" };
export const ICON = { local: "memory", claude: "cloud", vision: "visibility" } as const;
export const STEP = ["Tries first", "If that can't answer", "Then"];
const ARI_CLAUDE_LAST = new Set(["ari.chat", "ari.tools"]); // Claude gets one last try there (not in private chats)

// "qwen2.5-coder:7b" -> "qwen2.5-coder 7B", "qwen3:latest" -> "qwen3", Claude "opus" -> "Claude opus".
export function prettyModel(m: Pick<SetupModel, "provider" | "model">): string {
  if (m.provider === "claude") return m.model ? `Claude ${m.model}` : "Claude";
  const [base, tag] = (m.model ?? "").split(":");
  if (!tag || tag === "latest") return base;
  return `${base} ${/^\d+(\.\d+)?[bm]$/i.test(tag) ? tag.toUpperCase() : tag}`;
}
// The board's label is "T1 · qwen3:latest" unless argus.yaml gave one; a plain model name reads better on cards.
export function displayName(m: SetupModel): string {
  return m.label && !/^[TV]\d+ · /.test(m.label) ? m.label : prettyModel(m);
}

export const ollamaKey = (name: string) => (name.includes(":") ? name : `${name}:latest`).toLowerCase();
export const orderOf = (r: WorkRow) => r.order ?? r.default;
export const firstFor = (rows: WorkRow[], name: string) => rows.filter((r) => orderOf(r)[0] === name).length;
export const anyFor = (rows: WorkRow[], name: string) => rows.filter((r) => orderOf(r).includes(name)).length;
export const claudeLast = (r: WorkRow) => ARI_CLAUDE_LAST.has(r.work);
// In the Ari group "Ari's chat" reads as "Chat"; elsewhere (the editor's title) the full name.
export const shortLabel = (r: WorkRow) => (r.kind === "ari" ? r.label.replace(/^Ari's (\w)/, (_, c: string) => c.toUpperCase()) : r.label);

export type CardStatus = { word: string; tone: "ok" | "busy" | "warn" | "bad"; pct?: number };

// What a model card's label says: downloading, not on the PC, paused by its breaker, or ready.
export function cardStatus(m: SetupModel, snap: TierSnap | undefined, pull: Pull | undefined, ollama: OllamaList | null): CardStatus {
  if (pull && ["queued", "leased", "running", "waiting", "retry"].includes(pull.state)) {
    return { word: "Downloading", tone: "busy", pct: pull.progress?.pct ?? 0 };
  }
  const local = m.provider === "ollama";
  const have = !local || !ollama?.reachable || ollama.models.some((o) => ollamaKey(o.name) === ollamaKey(m.model ?? ""));
  if (!have) return { word: pull?.state === "dead" ? "Download failed" : "Not on the PC", tone: "bad" };
  if (snap?.state === "open") return { word: "Paused", tone: "warn" };
  if (snap?.state === "half_open") return { word: "Trying again", tone: "warn" };
  return { word: "Ready", tone: "ok" };
}

// Calls per day for the last `days` days (oldest first), from /models/usage.
export function week(daily: Daily, tier: string, days = 7, now = new Date()): number[] {
  const out: number[] = [];
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    out.push(daily.find((x) => x.day === key && x.tier === tier.toLowerCase())?.n ?? 0);
  }
  return out;
}

export function sparkPath(series: number[], w = 140, h = 28): string {
  const max = Math.max(1, ...series);
  return "M" + series.map((v, i) => `${((i / Math.max(1, series.length - 1)) * w).toFixed(1)},${(h - 2 - (v / max) * (h - 6)).toFixed(1)}`).join("L");
}

export function summary(setup: Setup): string {
  const changed = setup.work.filter((r) => r.order).length;
  const counts = setup.models.map((m) => [m, firstFor(setup.work, m.name)] as const).sort((a, b) => b[1] - a[1]);
  const top = counts[0]?.[0];
  const head = `${setup.models.length} ${setup.models.length === 1 ? "model" : "models"}.`;
  const most = top ? ` Most work starts on ${displayName(top)}.` : "";
  return head + most + (changed ? ` ${changed} ${changed === 1 ? "job runs" : "jobs run"} in your own order.` : " Everything runs as argus.yaml says.");
}

// The editor's plain sentence: what will happen with this order.
export function story(order: string[], names: Record<string, string>, row: WorkRow, hasClaude: (n: string) => boolean): string {
  const n = order.map((t) => names[t] ?? t);
  if (!n.length) return "";
  let s = `${n[0]} answers first`;
  if (n.length > 1) s += `. If it can't, ${n.slice(1).join(", then ")} ${n.length > 2 ? "take" : "takes"} over`;
  if (claudeLast(row) && !order.some(hasClaude)) s += ". Claude gets one last try, except in private chats";
  if (order.some(hasClaude)) s += ". Claude's turn counts against the daily cap";
  return s + ".";
}

// The same rule the server keeps: one model on your PC stays (private work never goes to Claude); vision is local.
export function orderProblem(order: string[], row: WorkRow, byName: Record<string, SetupModel>): string | null {
  if (!order.length) return "Pick at least one model.";
  if (!order.some((t) => byName[t] && byName[t].provider !== "claude")) return "Keep at least one model that runs on your PC.";
  if (row.local_only && order.some((t) => byName[t]?.provider === "claude")) return "Pictures stay on your machines: local models only.";
  return null;
}

export const GROUPS: { kind: WorkRow["kind"]; label: string; icon: "neurology" | "extension" | "tune" }[] = [
  { kind: "ari", label: "Ari", icon: "neurology" },
  { kind: "plugin", label: "Plugins", icon: "extension" },
  { kind: "default", label: "Other", icon: "tune" },
];
