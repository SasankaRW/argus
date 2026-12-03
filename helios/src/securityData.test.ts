import { describe, expect, it } from "vitest";
import {
  type Finding, type Findings, type PortRow, evidenceLine, portGroups, firewallLine, firstFindings, hostsLine, machineName, status, summary,
} from "./securityData";

const f = (severity: Finding["severity"], port: number, machine = "pc"): Finding => ({
  id: `${machine}:tcp:${port}`, rule: "x", machine, severity, title: `t${port}`, why: "", fix_hint: "",
  evidence: { port, proto: "tcp", program: "svchost", addr: "0.0.0.0", exposure: "all" },
});
const machine = { machine: "pc", host: "SasPC", os: "windows", sentry: "0.1.0", received: 1, silent: false,
  listening: 1, connections: 0, firewall: {}, errors: [] };
const data = (findings: Finding[], ok: (boolean | null)[] = [true]): Findings => ({
  findings, machines: [machine], selfcheck: ok.map((o, i) => ({ check: `c${i}`, ok: o, detail: "" })),
});

describe("status", () => {
  it("counts what needs a look", () => {
    expect(status(null)).toEqual({ text: "Loading", tone: "idle" });
    expect(status({ ...data([]), machines: [] }).text).toBe("No sentry installed yet");
    expect(status(data([f("info", 135), f("low", 1)]))).toEqual({ text: "All clear", tone: "ok" });
    expect(status(data([f("high", 3389), f("high", 445), f("medium", 22), f("low", 9)]))).toEqual(
      { text: "3 things to look at", tone: "warn" });
    expect(status(data([f("medium", 22)], [false])).tone).toBe("bad");  // Argus itself failing is never just amber
    expect(status(data([f("critical", 1)])).text).toBe("1 thing to look at");
  });
});

describe("findings lists", () => {
  const all = [f("high", 3389), f("high", 445), f("medium", 22), f("low", 1), f("low", 2), f("info", 135)];
  it("summarises without info", () => {
    expect(summary(all)).toBe("2 high · 1 medium · 2 low");
    expect(summary([f("info", 1)])).toBe("nothing to look at");
  });
  it("shows the serious ones first and says what's held back", () => {
    const { shown, more } = firstFindings(all, 3);
    expect(shown.map((x) => x.evidence.port)).toEqual([3389, 445, 22]);
    expect(more).toBe("Show 2 low, 1 information");
    expect(firstFindings([f("high", 1)]).more).toBe("");
  });
  it("writes the evidence line", () => {
    expect(evidenceLine(f("high", 3389), machineName)).toBe("PC · tcp 3389 · svchost · 0.0.0.0");
    expect(machineName("laptop")).toBe("Calypso");
    expect(machineName("nas")).toBe("Nas");
  });
});

describe("lines", () => {
  it("says what a plugin reached and tried", () => {
    const p = { plugin: "web", may: ["*"], refused: 1, calls: 3, hosts: [
      { host: "daraz.lk", calls: 3, refused: 0, errors: 0, bytes: 1, last: 1, allowed: true },
      { host: "192.168.8.1", calls: 0, refused: 1, errors: 0, bytes: 0, last: 1, allowed: false }] };
    expect(hostsLine(p)).toBe("any public site · daraz.lk 3 · tried 192.168.8.1 (not in its manifest)");
    expect(hostsLine({ plugin: "x", may: [], refused: 0, calls: 0, hosts: [] })).toBe("nothing yet");
  });
  it("says the firewall plainly", () => {
    expect(firewallLine({ enabled: true, profiles: { domain: true, private: true, public: true } })).toBe("firewall on (all profiles)");
    expect(firewallLine({ enabled: false, profiles: { ufw: false } })).toBe("firewall off (ufw)");
    expect(firewallLine({})).toBe("firewall unknown");
  });
});

describe("portGroups", () => {
  it("lists every port, grouped widest first, no empty groups", () => {
    const r = (port: number, exposure: PortRow["exposure"]): PortRow => ({ port, proto: "tcp", exposure, program: "", name: "" });
    const g = portGroups([r(3389, "all"), r(11434, "local"), r(443, "tailnet"), r(445, "all"), r(8384, "local")]);
    expect(g.map((x) => [x.title, x.rows.length])).toEqual([
      ["Open to every network", 2], ["Only on your tailnet", 1], ["Only this machine", 2]]);
  });
});
