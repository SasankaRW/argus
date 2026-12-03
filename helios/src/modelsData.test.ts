import { describe, expect, it } from "vitest";
import {
  type SetupModel, type WorkRow, anyFor, cardStatus, displayName, firstFor, orderProblem, prettyModel, shortLabel,
  sparkPath, story, summary, week,
} from "./modelsData";

const m = (name: string, provider: "ollama" | "claude", model: string | null, extra: Partial<SetupModel> = {}): SetupModel => ({
  name, provider, model, label: `${name} · ${model}`, group: "pc", vision: false, added: false, ...extra,
});
const T1 = m("T1", "ollama", "qwen3:latest"), T2 = m("T2", "ollama", "qwen2.5-coder:7b"), T3 = m("T3", "claude", null, { label: "T3 · Claude" });
const V1 = m("V1", "ollama", "qwen2.5vl:7b", { vision: true });
const row = (work: string, def: string[], order: string[] | null = null, extra: Partial<WorkRow> = {}): WorkRow => ({
  work, label: work, kind: "plugin", about: "", default: def, order, local_only: false, ...extra,
});
const byName = { T1, T2, T3, V1 };

describe("names", () => {
  it("reads model names the way people say them", () => {
    expect(prettyModel(T1)).toBe("qwen3");
    expect(prettyModel(T2)).toBe("qwen2.5-coder 7B");
    expect(prettyModel(T3)).toBe("Claude");
    expect(prettyModel(m("T5", "claude", "opus"))).toBe("Claude opus");
    expect(displayName(T1)).toBe("qwen3");
    expect(displayName({ ...T1, label: "Main brain" })).toBe("Main brain");
    expect(shortLabel(row("ari.chat", ["T1"], null, { kind: "ari", label: "Ari's chat" }))).toBe("Chat");
  });
});

describe("card status", () => {
  const ollama = { reachable: true, models: [{ name: "qwen3:latest", size_gb: 5.2 }] };
  it("says downloading, missing, paused or ready", () => {
    const pull = { job_id: "j", name: "gemma4:12b", tier: "T4", state: "running", error: null, progress: { pct: 38, done: 1, total: 2, status: "pulling" } };
    expect(cardStatus(m("T4", "ollama", "gemma4:12b"), undefined, pull, ollama)).toEqual({ word: "Downloading", tone: "busy", pct: 38 });
    expect(cardStatus(m("T4", "ollama", "gemma4:12b"), undefined, { ...pull, state: "dead" }, ollama).word).toBe("Download failed");
    expect(cardStatus(T2, undefined, undefined, ollama).word).toBe("Not on the PC");
    expect(cardStatus(m("T9", "ollama", "qwen3"), undefined, undefined, ollama).word).toBe("Ready"); // no tag = latest
    expect(cardStatus(T3, { tier: "T3", state: "open", retry_after: 5, calls: 0, failures: 3, last_error: null }, undefined, ollama).word).toBe("Paused");
    expect(cardStatus(T2, undefined, undefined, { reachable: false, models: [] }).word).toBe("Ready"); // can't tell from here
  });
});

describe("work", () => {
  const rows = [row("a", ["T1", "T2", "T3"]), row("b", ["T1", "T2"], ["T2", "T1"]), row("ari.vision", ["V1"], null, { local_only: true })];
  it("counts what each model does", () => {
    expect(firstFor(rows, "T1")).toBe(1);
    expect(firstFor(rows, "T2")).toBe(1);
    expect(anyFor(rows, "T2")).toBe(2);
    expect(summary({ models: [T1, T2, T3, V1], chain: [], work: rows })).toBe("4 models. Most work starts on qwen3. 1 job runs in your own order.");
  });
  it("tells what an order will do, in words", () => {
    const names = { T1: "qwen3", T2: "coder", T3: "Claude" };
    const isClaude = (t: string) => t === "T3";
    expect(story(["T1", "T2"], names, row("ari.tools", ["T1"]), isClaude)).toBe(
      "qwen3 answers first. If it can't, coder takes over. Claude gets one last try, except in private chats.");
    expect(story(["T1", "T3"], names, row("gmail", ["T1"]), isClaude)).toBe(
      "qwen3 answers first. If it can't, Claude takes over. Claude's turn counts against the daily cap.");
  });
  it("keeps the same rules as the server", () => {
    expect(orderProblem([], rows[0], byName)).toMatch(/at least one/);
    expect(orderProblem(["T3"], rows[0], byName)).toMatch(/runs on your PC/);
    expect(orderProblem(["V1", "T3"], rows[2], byName)).toMatch(/Pictures/);
    expect(orderProblem(["T2", "T3"], rows[0], byName)).toBeNull();
  });
});

describe("week", () => {
  it("lines calls up by day, oldest first", () => {
    const now = new Date(2026, 11, 3, 15);
    expect(week([{ day: "2026-12-03", tier: "t1", n: 9 }, { day: "2026-12-01", tier: "t1", n: 4 }, { day: "2026-12-03", tier: "t2", n: 1 }], "T1", 3, now))
      .toEqual([4, 0, 9]);
    expect(sparkPath([0, 10], 10, 10)).toBe("M0.0,8.0L10.0,4.0");
  });
});
