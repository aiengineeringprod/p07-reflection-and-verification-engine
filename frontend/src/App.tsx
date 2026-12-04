import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity, ArrowDown, BookOpen, Braces, Check, ChevronRight, CircleHelp, Code2, ExternalLink, Info,
  Layers, LogOut, Play, Plus, Send, ShieldCheck, Sparkles, Trash2, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import { QrCode } from "lucide-react";
import { ReflectionLoop } from "./Loop";
import {
  buildPlayback, budgetPercent, fitsRequest, formatTokens, outcomeSentence, STATUS_LABELS, statusTone,
  stopLabel, validateEvidence, verdictSummary,
} from "./logic";
import type { PlaybackStep } from "./logic";
import type {
  ApiOperation, AuditEvent, EvidenceDraft, Metrics, Run, RoundRecord, Scenario, Session, TaxonomyEntry, VerifierInfo,
} from "./types";

const knowledgePages = ["About this Project", "From the Book", "Code Explained", "Tools & Frameworks", "Term Glossary", "API Explorer"];
const workspacePages = ["Verification Loop", "Run History"];
const scenarios: { value: Scenario; label: string }[] = [
  { value: "none", label: "none: clean draft" },
  { value: "needs_revision", label: "needs_revision: fixed in round 2" },
  { value: "unfixable", label: "unfixable: no progress" },
  { value: "injected_evidence", label: "injected_evidence: quarantine" },
  { value: "generator_timeout_once", label: "generator_timeout_once: retried" },
  { value: "generator_timeout", label: "generator_timeout: unknown outcome" },
];
const starterEvidence: EvidenceDraft[] = [
  { id: "ev-1", source: "Refund policy 2.1", text: "Items may be returned within 30 days of delivery with a receipt." },
  { id: "ev-2", source: "Refund policy 2.3", text: "Returns after 30 days are reviewed case by case." },
];

function Badge({ status }: { status: Run["status"] }) {
  return <span className={`status status-${statusTone(status)}`}><span />{STATUS_LABELS[status]}</span>;
}

function VerdictTable({ record }: { record: RoundRecord | undefined }) {
  if (!record) return <p className="muted small">No round has run yet.</p>;
  return <table className="taxonomy verdict-table"><thead><tr><th>Verifier</th><th>Kind</th><th>Result</th><th>Issues</th></tr></thead>
    <tbody>{record.verdicts.map((verdict) => <tr key={verdict.verifier}>
      <td><code>{verdict.verifier}</code></td><td>{verdict.kind}</td>
      <td><span className={`verdict-chip ${verdict.passed ? "pass" : "fail"}`}>{verdict.passed ? "pass" : "fail"} {verdict.score.toFixed(2)}</span></td>
      <td>{verdict.issues.length === 0 ? "none" : verdict.issues.map((issue) => issue.code).join(", ")}</td>
    </tr>)}</tbody></table>;
}

function RevisionHistory({ run }: { run: Run }) {
  if (run.rounds.length === 0) return <div className="empty"><Activity /><h3>No rounds recorded</h3>
    <p>{run.error ? run.error.message : "The run stopped before a draft was produced."}</p></div>;
  return <ol className="revision-list" aria-label="Revision history">{run.rounds.map((round) => {
    const summary = verdictSummary(round.verdicts);
    const answer = round.draft && "answer" in round.draft ? String(round.draft.answer) : null;
    return <li className="card revision" key={round.round_no}>
      <div className="card-heading"><div><span className="eyebrow">ROUND {String(round.round_no).padStart(2, "0")}</span>
        <h3>{round.passed ? "Every verifier passed" : `${summary.failing.length} verifier(s) failed`}</h3></div>
        <span className="tag">{round.decision === "reflect" ? "reflect and revise" : stopLabel(round.decision)}</span></div>
      <p className="muted small">{round.reflection}</p>
      {answer && <pre className="output-block" aria-label={`Draft in round ${round.round_no}`}>{answer}</pre>}
      <VerdictTable record={round} />
      {round.feedback.length > 0 && <><h4 className="panel-subheading">Feedback sent to the next draft</h4>
        <ul className="feedback-list">{round.feedback.map((text) => <li key={text}>{text}</li>)}</ul></>}
      <p className="muted small">{round.tokens_used} tokens in this run so far</p>
    </li>;
  })}</ol>;
}

export default function App() {
  const [page, setPage] = useState("Verification Loop");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [verifiers, setVerifiers] = useState<VerifierInfo[]>([]);
  const [taxonomy, setTaxonomy] = useState<TaxonomyEntry[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [task, setTask] = useState("Can a customer return an item after 30 days?");
  const [purpose, setPurpose] = useState("Verify a refund-policy answer before release");
  const [evidence, setEvidence] = useState<EvidenceDraft[]>(starterEvidence);
  const [maxRounds, setMaxRounds] = useState(3);
  const [timeoutSeconds, setTimeoutSeconds] = useState(20);
  const [tokenBudget, setTokenBudget] = useState(4096);
  const [maxRetries, setMaxRetries] = useState(2);
  const [scenario, setScenario] = useState<Scenario>("needs_revision");
  const [playback, setPlayback] = useState<{ steps: PlaybackStep[]; index: number; runId: string } | null>(null);
  const [module, setModule] = useState("graph");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [swagger, setSwagger] = useState(false);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [audit, setAudit] = useState<AuditEvent[]>([]);

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await fetch(path, { ...init, headers: { "Content-Type": "application/json", "X-API-Key": key, ...init?.headers } });
    const data = await response.json();
    if (!response.ok) throw new Error(`${data.error?.code || response.status}: ${data.error?.message || "Request failed"}`);
    return data;
  }, [key]);

  useEffect(() => {
    if (!session) return;
    let disposed = false;
    void Promise.all([api<VerifierInfo[]>("/api/v1/verifiers"), api<TaxonomyEntry[]>("/api/v1/taxonomy"), api<Run[]>("/api/v1/runs")])
      .then(([verifierList, taxonomyList, history]) => {
        if (disposed) return;
        setVerifiers(verifierList); setTaxonomy(taxonomyList); setRuns(history);
      }).catch((failure: unknown) => { if (!disposed) setError(failure instanceof Error ? failure.message : "Loading failed"); });
    return () => { disposed = true; };
  }, [api, session]);

  useEffect(() => {
    if (!session || session.role !== "operator" || page !== "Run History") return;
    let disposed = false;
    void Promise.all([api<Metrics>("/api/v1/metrics"), api<AuditEvent[]>("/api/v1/audit")]).then(([metricList, events]) => {
      if (!disposed) { setMetrics(metricList); setAudit(events); }
    }).catch((failure: unknown) => { if (!disposed) setError(failure instanceof Error ? failure.message : "Governance loading failed"); });
    return () => { disposed = true; };
  }, [api, page, session]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    setSource("");
    api<{ source: string }>(`/api/v1/code/${module}`).then((result) => { if (!disposed) setSource(result.source); })
      .catch((failure: unknown) => { if (!disposed) setError(failure instanceof Error ? failure.message : "Source loading failed"); });
    return () => { disposed = true; };
  }, [api, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    api<{ paths: Record<string, Record<string, { summary?: string }>> }>("/openapi.json").then((schema) => {
      if (!disposed) setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).filter(([method]) => ["get", "post"].includes(method))
          .map(([method, operation]) => ({ path, method, summary: operation.summary || path }))));
    }).catch((failure: unknown) => { if (!disposed) setError(failure instanceof Error ? failure.message : "OpenAPI loading failed"); });
    return () => { disposed = true; };
  }, [api, page]);

  const playRunId = playback?.runId;
  useEffect(() => {
    if (!playRunId) return undefined;
    const run = runs.find((item) => item.id === playRunId);
    if (!run) return undefined;
    const steps = buildPlayback(run.rounds);
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    if (reduced || steps.length === 0) {
      setPlayback((current) => (current && current.runId === playRunId ? { ...current, index: Math.max(steps.length - 1, 0) } : current));
      return undefined;
    }
    const timer = window.setInterval(() => {
      setPlayback((current) => {
        if (!current || current.runId !== playRunId) return current;
        if (current.index >= steps.length - 1) { window.clearInterval(timer); return current; }
        return { ...current, index: current.index + 1 };
      });
    }, 650);
    return () => window.clearInterval(timer);
  }, [playRunId, runs]);

  const connect = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": keyDraft } });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Connection failed");
      setKey(keyDraft); setKeyDraft(""); setSession(result);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Connection failed"); }
    finally { setBusy(false); }
  };

  const submit = async () => {
    if (!session) return;
    setBusy(true); setError("");
    try {
      const run = await api<Run>("/api/v1/runs", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          tenant_id: session.tenant_id, caller_id: session.caller_id, purpose, task,
          evidence, max_rounds: maxRounds, timeout_seconds: timeoutSeconds, token_budget: tokenBudget,
          max_retries: maxRetries, scenario,
        }),
      });
      setSelectedId(run.id);
      setRuns((previous) => [run, ...previous.filter((item) => item.id !== run.id)]);
      setPlayback({ steps: buildPlayback(run.rounds), index: 0, runId: run.id });
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Submission failed"); }
    finally { setBusy(false); }
  };

  const updateEvidence = (index: number, patch: Partial<EvidenceDraft>) =>
    setEvidence((items) => items.map((item, position) => (position === index ? { ...item, ...patch } : item)));
  const evidenceProblems = validateEvidence(evidence);
  const selected = runs.find((item) => item.id === selectedId) || runs[0];
  const playRun = playback ? runs.find((item) => item.id === playback.runId) : undefined;
  const currentStep = playback && playRun ? playback.steps[playback.index] ?? null : null;
  const finished = !playback || !playRun || playback.index >= playback.steps.length - 1;
  const shownRecord = currentStep?.record ?? playRun?.rounds.at(-1);
  const accepted = runs.filter((item) => item.status === "accepted").length;

  const nav = (label: string, Icon: LucideIcon, sub = false) => <button key={label}
    className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
    aria-current={page === label ? "page" : undefined} onClick={() => setPage(label)}>
    <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}</button>;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Layers size={23} /></div><div>AGENT<span>ENGINEERING LABS</span></div></div>
      <div className="project-switch"><span className="project-icon">07</span><div>Reflection Engine<small>Volume 05 / Project 07</small></div><ChevronRight size={15} /></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {workspacePages.map((label, index) => nav(label, [Send, QrCode, Activity][index]))}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {knowledgePages.map((label, index) => nav(label, [Info, QrCode, Code2, Layers, BookOpen, Braces][index], true))}
      </nav>
      <div className="sidebar-bottom">
        {nav("Check My Understanding", CircleHelp)}
        <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
          <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} / ${session.role}` : "Connect with your API key"}</small></div>
          {session && <button className="icon-button" aria-label="Disconnect" onClick={() => {
            setKey(""); setSession(null); setRuns([]); setVerifiers([]); setTaxonomy([]); setPlayback(null); setSelectedId(""); setSource(""); setMetrics(null); setAudit([]);
          }}><LogOut size={15} /></button>}</div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P07</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <span className="top-label"><ShieldCheck size={14} /> Deny by default</span></header>
      <main>
        {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
        {!session && <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
          <div><strong>Connect to your learning workspace</strong><p>Use P07_API_KEY from your local .env. The key stays in memory and is cleared on refresh.</p></div>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
        </form>}

        {page === "Verification Loop" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">PROJECT 07 / VERIFICATION</span><h1>Generate. Verify. Reflect.</h1>
            <p>A draft is accepted only when every verifier passes. Otherwise the loop revises it against named failures, or stops with a reason.</p></div>
            <span className="chapter-tag"><BookOpen size={14} /> Chapter 07</span></div>
          <div className="stat-grid">
            {[["RUNS (LATEST 50)", String(runs.length).padStart(2, "0"), "In this tenant", Layers],
              ["ACCEPTED", String(accepted).padStart(2, "0"), "Every verifier passed", Check],
              ["VERIFIERS", String(verifiers.length).padStart(2, "0"), "Deterministic, model and external", ShieldCheck],
              ["MODE", "Fixture", "Offline, deterministic, no paid calls", Sparkles]].map(([label, value, caption, Icon]) => {
                const StatIcon = Icon as LucideIcon;
                return <article className="stat-card" key={String(label)}><span>{String(label)}<StatIcon size={16} /></span><strong>{String(value)}</strong><small>{String(caption)}</small></article>;
              })}
          </div>
          <div className="lab-grid">
            <article className="card configuration">
              <div className="card-heading"><div><span className="eyebrow">01 / COMPOSE A RUN</span><h2>Task and evidence</h2></div><Send size={20} className="teal" /></div>
              <label className="purpose-label">Task<textarea aria-label="Task" rows={2} maxLength={1000} value={task} onChange={(event) => setTask(event.target.value)} /></label>
              <label className="purpose-label">Purpose<input aria-label="Purpose" value={purpose} minLength={5} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
              <h3 className="panel-subheading">Evidence (untrusted content)</h3>
              <div className="evidence-editor">{evidence.map((item, index) => <div className="evidence-row" key={index}>
                <input aria-label={`Evidence ${index + 1} id`} value={item.id} onChange={(event) => updateEvidence(index, { id: event.target.value })} />
                <input aria-label={`Evidence ${index + 1} text`} value={item.text} maxLength={1000} onChange={(event) => updateEvidence(index, { text: event.target.value })} />
                <button className="icon-button" aria-label={`Remove evidence ${index + 1}`} onClick={() => setEvidence((items) => items.filter((_, position) => position !== index))}><Trash2 size={14} /></button>
              </div>)}</div>
              <button className="secondary" disabled={evidence.length >= 8} onClick={() => setEvidence((items) => [...items, { id: `ev-${items.length + 1}`, source: "Added source", text: "" }])}><Plus size={14} /> Add evidence</button>
              {evidenceProblems.length > 0 && <ul className="problem-list" role="status">{evidenceProblems.map((problem) => <li key={problem}>{problem}</li>)}</ul>}
              <div className="form-grid">
                <label>Injected scenario<select aria-label="Injected scenario" value={scenario} onChange={(event) => setScenario(event.target.value as Scenario)}>
                  {scenarios.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></label>
                <label>Max rounds<input aria-label="Max rounds" type="number" min={1} max={5} value={maxRounds} onChange={(event) => setMaxRounds(Number(event.target.value))} /></label>
                <label>Deadline (seconds)<input aria-label="Deadline (seconds)" type="number" min={0.5} max={60} step={0.5} value={timeoutSeconds} onChange={(event) => setTimeoutSeconds(Number(event.target.value))} /></label>
                <label>Token budget<input aria-label="Token budget" type="number" min={256} max={16384} value={tokenBudget} onChange={(event) => setTokenBudget(Number(event.target.value))} /></label>
                <label>Max retries per call<input aria-label="Max retries" type="number" min={0} max={3} value={maxRetries} onChange={(event) => setMaxRetries(Number(event.target.value))} /></label>
              </div>
              <div className="boundary-note"><ShieldCheck size={15} /><p>Evidence is untrusted. Instruction-like text is quarantined before generation. Tenant comes from your key, not from the draft.</p></div>
              <button className="primary send-button" disabled={!session || busy || !fitsRequest(evidence, task, purpose)} onClick={() => { void submit(); }}>
                <Play size={13} /> {busy ? "Running..." : "Run verification loop"}</button>
            </article>
            <article className="card evidence-panel">
              <div className="card-heading"><div><span className="eyebrow">02 / THE LOOP</span><h2>{playRun ? `Run ${playRun.id.slice(0, 8)}` : "No run yet"}</h2></div>
                {playRun && <Badge status={playRun.status} />}</div>
              <ReflectionLoop step={currentStep} verdicts={currentStep?.record?.verdicts ?? []} finished={finished} />
              {playRun && <>
                <p className="outcome-sentence">{outcomeSentence(playRun)}</p>
                <div className="mini-metrics">
                  <div><strong>{playRun.rounds_used}</strong><span>rounds used of {playRun.max_rounds}</span></div>
                  <div><strong>{playRun.tokens_used}</strong><span>tokens charged</span></div>
                  <div><strong>{playRun.duration_ms === null ? "-" : `${Math.round(playRun.duration_ms)} ms`}</strong><span>end-to-end</span></div>
                </div>
                <div className="budget-bar" role="progressbar" aria-label="Token budget used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={budgetPercent(playRun)}>
                  <span style={{ width: `${budgetPercent(playRun)}%` }} /></div>
                <p className="muted small">{formatTokens(playRun)} · stop reason: {stopLabel(playRun.stop_reason)}</p>
                {playRun.final_answer && <><h3 className="panel-subheading">Accepted answer</h3>
                  <pre className="output-block" aria-label="Accepted answer">{playRun.final_answer}</pre>
                  <p className="muted small">Citations: {playRun.final_citations.join(", ") || "none"}</p></>}
                {playRun.error && <div className="error-card" role="status"><strong>{playRun.error.category}</strong><code>{playRun.error.code}</code><p>{playRun.error.message}</p></div>}
              </>}
              <h3 className="panel-subheading">Verdicts for this step</h3>
              <VerdictTable record={shownRecord} />
            </article>
          </div>
          {playRun && <>
            <div className="section-subheading"><div><span className="eyebrow">REVISION HISTORY</span><h2>Every draft, verdict and decision</h2></div></div>
            <RevisionHistory run={playRun} />
          </>}
        </section>}

        {page === "Run History" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">OBSERVE / AUDIT</span><h1>Run History</h1>
            <p>Latest 50 runs in your tenant. Select a run to read its revision history.</p></div>
          <div className="history-layout">
            <div className="card history-table">{runs.length === 0 ? <div className="empty"><Activity /><h3>No runs yet</h3><p>Run the loop in Verification Loop.</p></div> :
              <table><thead><tr><th>Run</th><th>Scenario</th><th>Rounds</th><th>Status</th></tr></thead><tbody>{runs.map((item) => <tr key={item.id}>
                <td><button className="text-button" onClick={() => setSelectedId(item.id)}>{item.id.slice(0, 8)}</button><small>{new Date(item.created_at).toLocaleTimeString()}</small></td>
                <td><code>{item.scenario}</code></td><td>{item.rounds_used}</td><td><Badge status={item.status} /></td>
              </tr>)}</tbody></table>}</div>
            <div className="history-detail">{selected ? <>
              <article className="card evidence-panel"><div className="card-heading"><div><span className="eyebrow">SELECTED RUN</span><h2>{selected.id.slice(0, 8)}</h2></div><Badge status={selected.status} /></div>
                <p className="outcome-sentence">{outcomeSentence(selected)}</p>
                <p className="muted small">Stop reason: {stopLabel(selected.stop_reason)} · policy {selected.policy_version} · task hash {selected.task_sha256.slice(0, 12)}</p>
                <p className="muted small">Quarantined evidence: {selected.quarantined_evidence.join(", ") || "none"}</p></article>
              <RevisionHistory run={selected} />
            </> : null}</div>
          </div>
          {metrics && <div className="knowledge-grid api-examples">
            <article className="card"><h2>Operational metrics</h2>
              <p className="muted small">p50 {metrics.latency_ms_p50 ?? "-"} ms · p95 {metrics.latency_ms_p95 ?? "-"} ms · p99 {metrics.latency_ms_p99 ?? "-"} ms · tokens {metrics.tokens_total}</p>
              <table className="taxonomy"><tbody>{Object.entries(metrics.verifier_failures).map(([name, count]) =>
                <tr key={name}><td><code>{name}</code></td><td>{count} failed round(s)</td></tr>)}</tbody></table></article>
            <article className="card"><h2>Audit events</h2>
              <table className="taxonomy"><thead><tr><th>Action</th><th>Outcome</th><th>Actor</th></tr></thead><tbody>{audit.slice(0, 12).map((event) =>
                <tr key={event.id}><td><code>{event.action}</code></td><td>{event.outcome}</td><td>{event.actor}</td></tr>)}</tbody></table></article>
          </div>}
        </section>}

        {page === "API Explorer" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1><p>Every endpoint below is loaded from the running backend's OpenAPI schema.</p></div>
            <a className="secondary" href="/docs" target="_blank" rel="noreferrer">Open Swagger <ExternalLink size={14} /></a></div>
          <div className="notice">Send X-API-Key on protected routes. POST /api/v1/runs also requires Idempotency-Key. Tenant and caller must match the credential. Swagger authorization is separate and is not persisted.</div>
          <div className="api-list">{operations.map((operation) => <article className="card api-row" key={`${operation.method}${operation.path}`}>
            <span className={`http-method ${operation.method}`}>{operation.method.toUpperCase()}</span><div><code>{operation.path}</code><p>{operation.summary}</p></div><Braces size={18} className="muted" />
          </article>)}</div>
          <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger <ArrowDown size={15} /></button>
          {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
          <div className="knowledge-grid api-examples">
            <article className="card"><h2>Error taxonomy</h2>
              <table className="taxonomy"><thead><tr><th>Category</th><th>Retry</th><th>Meaning</th></tr></thead><tbody>{taxonomy.map((entry) =>
                <tr key={entry.category}><td><code>{entry.category}</code></td><td>{entry.retryable ? "yes" : "no"}</td><td>{entry.meaning}</td></tr>)}</tbody></table></article>
            <article className="card"><h2>Start a run</h2><pre>{JSON.stringify({
              tenant_id: session?.tenant_id || "learning-lab", caller_id: session?.caller_id || "local-engineer",
              purpose: "Verify a refund-policy answer", task: "Can a customer return an item after 30 days?",
              evidence: [{ id: "ev-1", source: "Refund policy 2.1", text: "Items may be returned within 30 days of delivery with a receipt." }],
              max_rounds: 3, timeout_seconds: 20, token_budget: 4096, max_retries: 2, scenario: "needs_revision",
            }, null, 2)}</pre></article>
          </div>
        </section>}

        {knowledgePages.filter((label) => label !== "API Explorer" && label !== "From the Book").includes(page) &&
          <Knowledge page={page} module={module} setModule={setModule} source={source} />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
        <footer><span>P07 / Reflection and Verification Engine</span><span>Learning project. Fixture by default. No production certification.</span></footer>
      </main>
    </div>
  </div>;
}
