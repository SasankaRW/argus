// The Security page (Argus Sentry; preview approved 2026-12-03): Argus itself first, then what to look at, the machines'
// ports with how exposed each is, and what each plugin reached. Fixes come with the fixer (the button says so meanwhile).
import { useEffect, useState } from "react";
import "./security.css";
import { api } from "./api";
import { ago } from "./format";
import { Ms } from "./m3";
import {
  EXPOSURE_LABEL, type Findings, type PluginTraffic, type PortRow, SEVERITY_LABEL, evidenceLine, firewallLine,
  firstFindings, hostsLine, machineName, portGroups, status, summary,
} from "./securityData";

function SelfCheck({ d }: { d: Findings }) {
  return (
    <section className="sec-card sec-self">
      <h2>Argus itself</h2>
      {d.selfcheck.map((c) => (
        <div className="sec-check" key={c.check}>
          <span className={`sec-tick ${c.ok === true ? "ok" : c.ok === false ? "no" : "na"}`}>
            {c.ok === true ? "✓" : c.ok === false ? "!" : "–"}
          </span>
          <div>{c.check}<small>{c.detail}</small></div>
        </div>
      ))}
    </section>
  );
}

function ToLookAt({ d }: { d: Findings }) {
  const [all, setAll] = useState(false);
  const { shown, more } = firstFindings(d.findings);
  const list = all ? d.findings : shown;
  return (
    <section className="sec-card">
      <h2>To look at <span className="sec-count">{summary(d.findings)}</span></h2>
      {list.length === 0 && <p className="sec-more">Nothing needs a look.</p>}
      {list.map((f) => (
        <div className="sec-finding" key={f.id}>
          <span className={`sec-sev ${f.severity}`}>{SEVERITY_LABEL[f.severity]}</span>
          <div>
            <b>{f.title}</b>
            <p>{f.why}</p>
            {f.fix_hint && <p className="sec-fix">{f.fix_hint}</p>}
            <div className="sec-meta">{evidenceLine(f, machineName)}</div>
          </div>
          {f.severity !== "info" && (
            <button className="sec-btn" disabled title="Fixes after your approval come in the next part of Argus Sentry">
              Fix (soon)
            </button>
          )}
        </div>
      ))}
      {more && <button className="sec-link" onClick={() => setAll(!all)}>{all ? "Show fewer" : more}</button>}
    </section>
  );
}

function Machines({ d }: { d: Findings }) {
  const [pick, setPick] = useState<string | null>(null);
  const [rows, setRows] = useState<PortRow[]>([]);
  const m = d.machines.find((x) => x.machine === pick) ?? d.machines[0];
  useEffect(() => {
    if (!m) return;
    api<{ ports: PortRow[] }>(`/security/ports?machine=${encodeURIComponent(m.machine)}`)
      .then((r) => setRows(r.ports)).catch(() => setRows([]));
  }, [m?.machine, m?.received]);
  if (!m) return null;
  return (
    <section className="sec-card">
      <h2>Open ports <span className="sec-count">{rows.length} on {machineName(m.machine)}</span></h2>
      <div className="sec-tabs">
        {d.machines.map((x) => (
          <button key={x.machine} className={`sec-tab${x.machine === m.machine ? " on" : ""}`} onClick={() => setPick(x.machine)}>
            {machineName(x.machine)}{x.silent && " (silent)"}
          </button>
        ))}
      </div>
      <p className="sec-more" style={{ marginTop: 0 }}>
        {m.connections} connections · {firewallLine(m.firewall)} · reported {ago(m.received)}
        {m.errors.length > 0 && <> · couldn't read: {m.errors.join("; ")}</>}
      </p>
      {portGroups(rows).map((g) => (
        <details className="sec-group" key={g.exposure} open>
          <summary><span className={`sec-exp ${g.exposure}`}>{EXPOSURE_LABEL[g.exposure]}</span> {g.title}
            <span className="sec-count"> {g.rows.length}</span></summary>
          <table className="sec-ports">
            <tbody>
              {g.rows.map((r) => (
                <tr key={`${r.proto}${r.port}`}>
                  <td className="mono">{r.port}</td>
                  <td className="sec-proto">{r.proto}</td>
                  <td>{r.name || r.program}{r.name && r.program ? <span className="sec-prog"> {r.program}</span> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      ))}
    </section>
  );
}

function Plugins() {
  const [ps, setPs] = useState<PluginTraffic[] | null>(null);
  useEffect(() => {
    api<{ plugins: PluginTraffic[] }>("/security/plugins?days=7").then((r) => setPs(r.plugins)).catch(() => setPs([]));
  }, []);
  const used = (ps ?? []).filter((p) => p.calls || p.refused).sort((a, b) => b.refused - a.refused || b.calls - a.calls);
  return (
    <section className="sec-card">
      <h2>Plugins' connections <span className="sec-count">last 7 days</span></h2>
      {ps === null ? <p className="sec-more">Loading</p> : used.length === 0 ? <p className="sec-more">No plugin called out this week.</p> : null}
      {used.map((p) => (
        <div className="sec-plug" key={p.plugin}>
          <b>{p.plugin}</b>
          <span className={`sec-pill${p.refused ? " bad" : ""}`}>{p.refused ? `${p.refused} refused` : "within its rules"}</span>
          <span className="sec-hosts">{hostsLine(p)}</span>
        </div>
      ))}
    </section>
  );
}

export function SecurityView() {
  const [d, setD] = useState<Findings | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    const load = () => api<Findings>("/security/findings").then((x) => { setD(x); setErr(""); })
      .catch((e: Error) => setErr(e.message));
    load();
    const i = window.setInterval(load, 60000);
    return () => window.clearInterval(i);
  }, []);
  const st = status(d);
  return (
    <div className="sec-page">
      <div className="sec-head">
        <span className={`sec-status ${st.tone}`}>{st.tone !== "idle" && <span className="sec-dot" />}{st.text}</span>
        {d && d.machines.length > 0 && (
          <span className="sec-sub">{d.machines.map((m) => machineName(m.machine)).join(" and ")} reporting</span>
        )}
      </div>
      {err && <p className="sec-more">Couldn't load: {err}</p>}
      {d && d.machines.length === 0 && (
        <section className="sec-card sec-empty">
          <Ms n="lock" />
          <div>
            <b>Install Argus Sentry on each machine to see its ports</b>
            <p>PC, in an administrator PowerShell: <code>scripts\sentry-install.ps1</code>. Calypso: <code>sudo deploy/linux/sentry-install.sh</code>.</p>
          </div>
        </section>
      )}
      {d && (
        <div className="sec-grid">
          <div className="sec-stack">
            <SelfCheck d={d} />
            {d.machines.length > 0 && <ToLookAt d={d} />}
          </div>
          <div className="sec-stack">
            {d.machines.length > 0 && <Machines d={d} />}
            <Plugins />
          </div>
        </div>
      )}
    </div>
  );
}
