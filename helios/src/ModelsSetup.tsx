// Helios > Models, top of the page (preview approved 2026-12-03): a status card, your models as live cards, and who
// does what: every kind of work with its models in order (the first tries, then the next). Editing and adding a model
// happen in a side sheet (a bottom sheet on phones). The server keeps the same rules (model_setup.py).
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import "./models.css";
import { api } from "./api";
import { Ms } from "./m3";
import {
  type CardStatus, type Daily, GROUPS, ICON, type Kind, type OllamaList, type Pull, ROLE, STEP, type Setup, type SetupModel,
  type TierSnap, type WorkRow, anyFor, cardStatus, claudeLast, displayName, kindOf, ollamaKey, orderOf, orderProblem,
  shortLabel, sparkPath, story, summary, week,
} from "./modelsData";

type Snap = { tiers: TierSnap[]; claude: { calls_today: number; calls_per_day: number } };
const calm = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

function CountUp({ to }: { to: number }) {
  const [n, setN] = useState(calm() ? to : 0);
  useEffect(() => {
    if (calm()) { setN(to); return; }
    const t0 = performance.now();
    let raf = 0;
    const tick = (t: number) => {
      const p = Math.min(1, (t - t0) / 900);
      setN(Math.round(to * (1 - Math.pow(1 - p, 3))));
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [to]);
  return <>{n}</>;
}

const COOKIE = (() => {
  let d = "";
  for (let i = 0; i <= 240; i++) {
    const a = (i / 240) * Math.PI * 2, r = 44 + 4 * Math.cos(a * 9);
    d += (i ? "L" : "M") + (50 + r * Math.cos(a)).toFixed(2) + " " + (50 + r * Math.sin(a)).toFixed(2);
  }
  return d + "Z";
})();

function Status({ setup, snap, pulls }: { setup: Setup; snap: Snap | null; pulls: Pull[] }) {
  const down = pulls.filter((p) => ["queued", "leased", "running", "waiting", "retry"].includes(p.state));
  const paused = snap?.tiers.filter((t) => t.state !== "closed").length ?? 0;
  return (
    <section className="mx-status mx-rise" aria-label="Summary">
      <div className="mx-cookie"><svg viewBox="0 0 100 100" aria-hidden="true"><path d={COOKIE} fill="#d5e3ff" /></svg><b><CountUp to={setup.models.length} /></b></div>
      <div className="mx-line1">{summary(setup)}</div>
      <div className="mx-chips">
        <span className="mx-chip"><span className={`mx-ping${paused ? " warn" : ""}`} />{paused ? `${paused} paused` : "All ready"}</span>
        {snap && <span className="mx-chip">Claude <b>{snap.claude.calls_today}/{snap.claude.calls_per_day}</b> today</span>}
        {down.map((p) => <span key={p.job_id} className="mx-chip"><span className="mx-ping busy" />Downloading {p.name} · <b>{Math.round(p.progress?.pct ?? 0)}%</b></span>)}
      </div>
    </section>
  );
}

function Card({ m, st, today, series, jobs, pressed, onClick, i }: { m: SetupModel; st: CardStatus; today: number; series: number[];
  jobs: number; pressed: boolean; onClick: () => void; i: number }) {
  const k = kindOf(m);
  const where = m.provider === "claude" ? "Cloud" : (m.group ?? "pc").toUpperCase() === "PC" ? "PC" : m.group ?? "PC";
  const downloading = st.word === "Downloading";
  return (
    <button type="button" className="mx-mc mx-rise" style={{ animationDelay: `${i * 50}ms` }} aria-pressed={pressed} onClick={onClick}>
      <span className="mx-top">
        <span className={`mx-tile ${k}`}><Ms n={downloading ? "download" : ICON[k]} fill /></span>
        <span className="mx-st"><span className={`mx-ping ${st.tone === "ok" ? "" : st.tone}`} />{st.word}</span>
      </span>
      <span className="mx-nm">{displayName(m)}</span>
      <span className="mx-role">{downloading ? "New model · downloading" : `${ROLE[k]} · ${jobs} ${jobs === 1 ? "job" : "jobs"}`}</span>
      {downloading ? (
        <>
          <span className="mx-num"><b><CountUp to={Math.round(st.pct ?? 0)} /></b><span>% downloaded</span></span>
          <span className="mx-viz"><span className="mx-bar"><i style={{ width: `${st.pct ?? 0}%` }} /></span></span>
        </>
      ) : (
        <>
          <span className="mx-num"><b><CountUp to={today} /></b><span>calls today</span></span>
          <span className="mx-viz"><svg className={`mx-spark ${k}`} viewBox="0 0 140 28" preserveAspectRatio="none" aria-label="calls over the last 7 days"><path d={sparkPath(series)} /></svg></span>
        </>
      )}
      <span className="mx-meta">{where} · {m.name}{m.model && m.provider === "ollama" ? ` · ${m.model}` : ""}{m.added ? " · added here" : ""}</span>
    </button>
  );
}

function Relay({ r, by }: { r: WorkRow; by: Record<string, SetupModel> }) {
  const o = orderOf(r).filter((t) => by[t]);
  if (!o.length) return <span className="mx-rn soft">no model</span>;
  const f = by[o[0]], fk = kindOf(f);
  const hasClaude = o.some((t) => by[t].provider === "claude");
  return (
    <div className="mx-relay">
      <span className={`mx-r1 ${fk}`}><span className="mx-tile"><Ms n={ICON[fk]} fill /></span>{displayName(f)}</span>
      {o.slice(1).map((t) => (
        <span key={t} style={{ display: "contents" }}><span className="mx-flow" /><span className={`mx-rn ${kindOf(by[t])}`}><i />{displayName(by[t])}</span></span>
      ))}
      {claudeLast(r) && !hasClaude && <><span className="mx-flow" /><span className="mx-rn soft">Claude, if needed</span></>}
      {o.length === 1 && !claudeLast(r) && <span className="mx-rn soft" style={{ marginLeft: 8 }}>no backup</span>}
    </div>
  );
}

function Editor({ r, setup, by, notReady, onClose, onSaved }: { r: WorkRow; setup: Setup; by: Record<string, SetupModel>;
  notReady: Record<string, string>; onClose: () => void; onSaved: (s: Setup, msg: string) => void }) {
  const [draft, setDraft] = useState<string[]>(orderOf(r).filter((t) => by[t]));
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const drag = useRef<number | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const names = Object.fromEntries(setup.models.map((m) => [m.name, displayName(m)]));
  const left = setup.models.filter((m) => !draft.includes(m.name) && !(r.local_only && m.provider === "claude"));
  const move = (from: number, to: number) => { const d = [...draft]; const [x] = d.splice(from, 1); d.splice(to, 0, x); setDraft(d); setErr(null); };
  const take = (i: number) => {
    const next = draft.filter((_, j) => j !== i);
    const why = orderProblem(next, r, by);
    if (why) { setErr(why); return; }
    setDraft(next); setErr(null);
  };
  const save = async (order: string[] | null) => {
    const why = order && orderProblem(order, r, by);
    if (why) { setErr(why); return; }
    setBusy(true);
    try {
      const same = order && order.join() === r.default.join();
      const s = await api<Setup>(`/models/assign/${encodeURIComponent(r.work)}`, { method: "PUT", body: JSON.stringify({ order: same ? null : order }) });
      const first = (order ?? r.default)[0];
      onSaved(s, `${r.label} now starts on ${names[first] ?? first}`);
    } catch (e) { setErr(String((e as Error).message)); setBusy(false); }
  };
  const changed = draft.join() !== r.default.join();
  return (
    <>
      <h3 id="mx-sheet-title">{r.label}</h3>
      <p className="mx-sub mx-clamp" title={r.about}>{r.about}</p>
      <div className="mx-steps">
        {draft.map((t, i) => {
          const m = by[t], k = kindOf(m);
          return (
            <div key={t}>
              {i > 0 && <div className="mx-join" />}
              <div className={`mx-step${over === i ? " over" : ""}`} draggable
                onDragStart={(e) => { drag.current = i; e.dataTransfer.effectAllowed = "move"; }}
                onDragOver={(e) => { if (drag.current !== null) { e.preventDefault(); setOver(i); } }}
                onDragLeave={() => setOver(null)}
                onDrop={(e) => { e.preventDefault(); if (drag.current !== null) move(drag.current, i); drag.current = null; setOver(null); }}
                onDragEnd={() => { drag.current = null; setOver(null); }}>
                <span className="mx-grip" title="Drag to reorder"><Ms n="drag_indicator" /></span>
                <span className={`mx-tile ${k}`}><Ms n={ICON[k]} fill /></span>
                <div><small>{STEP[Math.min(i, 2)]}</small><b>{displayName(m)}</b></div>
                <div className="mx-acts">
                  <button type="button" className="mx-ib" disabled={i === 0} onClick={() => move(i, i - 1)} aria-label={`Move ${displayName(m)} up`}><Ms n="arrow_upward" /></button>
                  <button type="button" className="mx-ib" disabled={i === draft.length - 1} onClick={() => move(i, i + 1)} aria-label={`Move ${displayName(m)} down`}><Ms n="arrow_downward" /></button>
                  <button type="button" className="mx-ib" onClick={() => take(i)} aria-label={`Take ${displayName(m)} off`}><Ms n="close" /></button>
                </div>
              </div>
            </div>
          );
        })}
      </div>
      {left.length > 0 && (
        <>
          <p className="mx-lbl">Add a backup</p>
          <div className="mx-pick">
            {left.map((m) => (
              <button key={m.name} type="button" disabled={!!notReady[m.name]} title={notReady[m.name]}
                onClick={() => { setDraft([...draft, m.name]); setErr(null); }}>
                <Ms n="add" />{displayName(m)}{notReady[m.name] ? ` · ${notReady[m.name].toLowerCase()}` : ""}
              </button>
            ))}
          </div>
        </>
      )}
      <div className="mx-story">{story(draft, names, r, (t) => by[t]?.provider === "claude")}</div>
      <p className="mx-note">{r.local_only
        ? "Pictures never leave your machines, so only local models are offered."
        : r.kind === "plugin" || r.kind === "default"
          ? "One model on your PC always stays in the list: private work, like mail, never goes to Claude. A plugin can still ask Claude itself for work it doesn't keep private, within its daily Claude budget."
          : "One model on your PC always stays in the list: a chat about your screen or clipboard never goes to Claude."}</p>
      <p className="mx-err" role="alert">{err}</p>
      <div className="mx-foot">
        {(changed || r.order) && <button type="button" className="mx-btn text" disabled={busy} onClick={() => save(null)}>Back to today's order</button>}
        <span className="grow" />
        <button type="button" className="mx-btn ghost" onClick={onClose}>Cancel</button>
        <button type="button" className="mx-btn" disabled={busy} onClick={() => save(draft)}>Save</button>
      </div>
    </>
  );
}

function HoldRemove({ name, label, onDone }: { name: string; label: string; onDone: (s: Setup | null, msg: string) => void }) {
  const ring = useRef<SVGCircleElement>(null);
  const raf = useRef(0);
  const reset = () => { cancelAnimationFrame(raf.current); if (ring.current) ring.current.style.strokeDashoffset = "75.4"; };
  const start = () => {
    const t0 = performance.now();
    const step = async (t: number) => {
      const p = Math.min(1, (t - t0) / 1200);
      if (ring.current) ring.current.style.strokeDashoffset = String(75.4 * (1 - p));
      if (p < 1) { raf.current = requestAnimationFrame(step); return; }
      try {
        onDone(await api<Setup>(`/models/added/${encodeURIComponent(name)}`, { method: "DELETE" }), `${label} removed`);
      } catch (e) { reset(); onDone(null, String((e as Error).message)); }
    };
    raf.current = requestAnimationFrame(step);
  };
  return (
    <button type="button" className="mx-hold" onPointerDown={start} onPointerUp={reset} onPointerLeave={reset} onPointerCancel={reset}>
      <svg viewBox="0 0 30 30" aria-hidden="true"><circle className="bg" cx="15" cy="15" r="12" /><circle ref={ring} className="fg" cx="15" cy="15" r="12" /></svg>
      Hold to remove
    </button>
  );
}

function Adder({ setup, ollama, onClose, onDone }: { setup: Setup; ollama: OllamaList | null; onClose: () => void;
  onDone: (s: Setup | null, msg: string) => void }) {
  const [src, setSrc] = useState<"pulled" | "download" | "claude">("pulled");
  const [name, setName] = useState("");
  const [vision, setVision] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const have = new Set(setup.models.filter((m) => m.provider === "ollama").map((m) => ollamaKey(m.model ?? "")));
  const notAdded = (ollama?.models ?? []).filter((o) => !have.has(ollamaKey(o.name)));
  const send = async (path: string, body: object, msg: string) => {
    setBusy(true); setErr(null);
    try { onDone(await api<Setup>(path, { method: "POST", body: JSON.stringify(body) }), msg); }
    catch (e) { setErr(String((e as Error).message)); setBusy(false); }
  };
  const opt = (s: typeof src, icon: "memory" | "download" | "cloud", t: string, d: string) => (
    <button type="button" className="mx-opt" aria-pressed={src === s} onClick={() => { setSrc(s); setErr(null); setName(""); }}>
      <span className={`mx-tile ${s === "claude" ? "claude" : ""}`}><Ms n={icon} fill /></span><b>{t}</b><small>{d}</small>
    </button>
  );
  const added = setup.models.filter((m) => m.added);
  return (
    <>
      <h3 id="mx-sheet-title">Add a model</h3>
      <p className="mx-sub">It joins your models and can be picked for any job.</p>
      <div className="mx-opts">
        {opt("pulled", "memory", "Already on the PC", "Pulled in Ollama, not added yet")}
        {opt("download", "download", "Download one", "Type its Ollama name; the PC downloads it")}
        {opt("claude", "cloud", "A Claude model", "Like opus or sonnet")}
      </div>
      {src === "pulled" && (
        !ollama ? <p className="mx-note">Asking Ollama…</p>
          : !ollama.reachable ? <p className="mx-note">Argus can't reach Ollama from here. Download one by name instead.</p>
            : notAdded.length === 0 ? <p className="mx-note">Every model in Ollama is already added.</p>
              : notAdded.map((o) => (
                <div key={o.name} className="mx-found">
                  <span><b>{o.name}</b> · {o.size_gb} GB{o.params ? ` · ${o.params}` : ""}</span>
                  <button type="button" className="mx-btn" disabled={busy} onClick={() => send("/models/added", { provider: "ollama", model: o.name, vision }, `${o.name} added`)}>Add</button>
                </div>
              ))
      )}
      {src === "download" && (
        <>
          <p className="mx-lbl">Ollama name</p>
          <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="gemma4:12b" spellCheck={false} autoComplete="off" />
          <p className="mx-note">The size shows as soon as the download starts. You can pick it for jobs once it's done.</p>
        </>
      )}
      {src === "claude" && (
        <>
          <p className="mx-lbl">Which Claude (empty: the claude command's own)</p>
          <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="opus" autoComplete="off" />
          <p className="mx-note">Uses the same daily cap. Claude never gets pictures or private work.</p>
        </>
      )}
      {src !== "claude" && <label className="mx-chk"><input type="checkbox" checked={vision} onChange={(e) => setVision(e.target.checked)} /> Reads pictures (a vision model)</label>}
      {src === "download" && <div><button type="button" className="mx-btn tert" disabled={busy || !name.trim()} onClick={() => send("/models/pull", { name: name.trim(), vision }, `Downloading ${name.trim()} on the PC`)}><Ms n="download" />Download</button></div>}
      {src === "claude" && <div><button type="button" className="mx-btn" disabled={busy} onClick={() => send("/models/added", { provider: "claude", model: name.trim() || null }, `Claude ${name.trim()} added`)}>Add Claude {name.trim()}</button></div>}
      <p className="mx-err" role="alert">{err}</p>
      {added.length > 0 && (
        <>
          <p className="mx-lbl">Added here</p>
          {added.map((m) => (
            <div key={m.name} className="mx-found">
              <span><b>{displayName(m)}</b> · {anyFor(setup.work, m.name)} jobs</span>
              <HoldRemove name={m.name} label={displayName(m)} onDone={onDone} />
            </div>
          ))}
        </>
      )}
      <div className="mx-foot"><span className="grow" /><button type="button" className="mx-btn ghost" onClick={onClose}>Close</button></div>
    </>
  );
}

export function ModelsSetup({ refreshKey }: { refreshKey: number }) {
  const [setup, setSetup] = useState<Setup | null>(null);
  const [snap, setSnap] = useState<Snap | null>(null);
  const [daily, setDaily] = useState<Daily>([]);
  const [ollama, setOllama] = useState<OllamaList | null>(null);
  const [pulls, setPulls] = useState<Pull[]>([]);
  const [filter, setFilter] = useState<"all" | "ari" | "plugin" | "changed">("all");
  const [q, setQ] = useState("");
  const [focus, setFocus] = useState<string | null>(null);
  const [sheet, setSheet] = useState<{ kind: "edit"; work: string } | { kind: "add" } | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const loadSetup = () => api<Setup>("/models/setup").then(setSetup).catch(() => {});
  useEffect(() => {
    loadSetup();
    api<Snap>("/models").then(setSnap).catch(() => {});
    api<{ daily: Daily }>("/models/usage").then((u) => setDaily(u.daily)).catch(() => {});
  }, [refreshKey]);
  useEffect(() => { api<OllamaList>("/models/ollama").then(setOllama).catch(() => {}); }, []);
  const downloading = pulls.some((p) => ["queued", "leased", "running", "waiting", "retry"].includes(p.state));
  useEffect(() => {
    let alive = true;
    const load = () => api<{ pulls: Pull[] }>("/models/pulls").then((r) => {
      if (!alive) return;
      setPulls((was) => {
        const finished = r.pulls.some((p) => p.state === "succeeded" && was.find((w) => w.job_id === p.job_id && w.state !== "succeeded"));
        if (finished) api<OllamaList>("/models/ollama").then(setOllama).catch(() => {});
        return r.pulls;
      });
    }).catch(() => {});
    load();
    const t = setInterval(load, downloading ? 2000 : 15000);
    return () => { alive = false; clearInterval(t); };
  }, [downloading]);
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(null), 2800); return () => clearTimeout(t); }, [toast]);
  useEffect(() => {
    if (!sheet) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setSheet(null); };
    addEventListener("keydown", esc);
    return () => removeEventListener("keydown", esc);
  }, [sheet]);

  const by = useMemo(() => Object.fromEntries((setup?.models ?? []).map((m) => [m.name, m])), [setup]);
  if (!setup) return <div className="mx"><div className="mx-status" style={{ minHeight: 124 }} /></div>;

  const pullFor = (m: SetupModel) => pulls.find((p) => p.tier === m.name || (m.model && ollamaKey(p.name) === ollamaKey(m.model)));
  const ql = q.trim().toLowerCase();
  const shown = setup.work.filter((r) => (filter === "all" || (filter === "changed" ? r.order : r.kind === filter))
    && (!ql || `${r.label} ${r.about}`.toLowerCase().includes(ql)) && (!focus || orderOf(r).includes(focus)));
  const fm = focus ? by[focus] : null;
  const editing = sheet?.kind === "edit" ? setup.work.find((r) => r.work === sheet.work) : undefined;
  const statusOf = (m: SetupModel) => cardStatus(m, snap?.tiers.find((t) => t.tier === m.name), pullFor(m), ollama);
  const notReady = Object.fromEntries(setup.models.map((m) => [m.name, statusOf(m)])
    .filter(([, st]) => ["Downloading", "Not on the PC", "Download failed"].includes((st as CardStatus).word))
    .map(([n, st]) => [n, (st as CardStatus).word]));
  const done = (s: Setup | null, msg: string) => { if (s) { setSetup(s); setSheet(null); } setToast(msg); };

  return (
    <div className="mx">
      <Status setup={setup} snap={snap} pulls={pulls} />

      <div className="mx-sh"><h2>Your models</h2>
        <span className="mx-sp"><button type="button" className="mx-btn" onClick={() => setSheet({ kind: "add" })}><Ms n="add" />Add a model</button></span>
      </div>
      <div className="mx-cards">
        {setup.models.map((m, i) => {
          const series = week(daily, m.name);
          return (
            <Card key={m.name} m={m} i={i} st={statusOf(m)}
              today={series[series.length - 1]} series={series} jobs={anyFor(setup.work, m.name)} pressed={focus === m.name}
              onClick={() => setFocus(focus === m.name ? null : m.name)} />
          );
        })}
      </div>

      <div className="mx-sh"><h2>Who does what</h2>
        <div className="mx-sp">
          <label className="mx-search"><Ms n="search" /><input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a job" aria-label="Find a job" /></label>
          {(["all", "ari", "plugin", "changed"] as const).map((f) => (
            <button key={f} type="button" className="mx-f" aria-pressed={filter === f} onClick={() => setFilter(f)}>
              {f === "all" ? "All" : f === "ari" ? "Ari" : f === "plugin" ? "Plugins" : "Changed"}
            </button>
          ))}
        </div>
      </div>
      {fm && (
        <div className="mx-focus"><Ms n={ICON[kindOf(fm) as Kind]} fill /><span>Jobs that use <b>{displayName(fm)}</b>: {shown.length}</span>
          <button type="button" onClick={() => setFocus(null)}>Show all</button></div>
      )}
      <div className="mx-table">
        {shown.length === 0 && <div className="mx-empty">{filter === "changed" && !ql && !focus ? "Nothing changed yet. Every job runs as argus.yaml says." : "No job matches. Try another word, or show all."}</div>}
        {GROUPS.map((g) => {
          const rows = shown.filter((r) => r.kind === g.kind);
          if (!rows.length) return null;
          return (
            <div key={g.kind}>
              <div className="mx-group"><Ms n={g.icon} fill />{g.label} <span className="n">{rows.length}</span></div>
              {rows.map((r) => (
                <div key={r.work} className="mx-tr" role="button" tabIndex={0} aria-label={`Change ${r.label}`}
                  onClick={() => setSheet({ kind: "edit", work: r.work })}
                  onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setSheet({ kind: "edit", work: r.work }); } }}>
                  <div className="mx-work"><b>{shortLabel(r)}</b><small title={r.about}>{r.about}</small>
                    {(r.order || r.local_only) && <div className="mx-tags">{r.order && <span className="mx-tag">your order</span>}{r.local_only && <span className="mx-tag lock">stays on your machines</span>}</div>}
                  </div>
                  <Relay r={r} by={by} />
                  <button type="button" className="mx-chg" tabIndex={-1}>Change</button>
                </div>
              ))}
            </div>
          );
        })}
      </div>

      {(sheet || toast) && createPortal(
        <div className="mx mx-layer">
          {sheet && (
          <>
            <div className="mx-scrim" onClick={() => setSheet(null)} />
            <aside className="mx-sheet" role="dialog" aria-modal="true" aria-labelledby="mx-sheet-title">
              {sheet.kind === "add"
                ? <Adder setup={setup} ollama={ollama} onClose={() => setSheet(null)} onDone={done} />
                : editing && <Editor key={editing.work} r={editing} setup={setup} by={by} notReady={notReady} onClose={() => setSheet(null)}
                  onSaved={(s, msg) => { setSetup(s); setSheet(null); setToast(msg); }} />}
            </aside>
          </>
        )}
          {toast && <div className="mx-toast" role="status">{toast}</div>}
        </div>, document.body)}
    </div>
  );
}
