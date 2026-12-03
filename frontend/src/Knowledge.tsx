import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const sourceModules = [
  "contracts", "config", "errors", "service", "store", "providers", "graph", "stop_rules", "feedback",
  "verifier_base", "verifier_schema", "verifier_citation", "verifier_policy", "verifier_injection",
  "verifier_self_critique", "verifier_external", "main",
] as const;

const moduleCaptions: Record<string, string> = {
  contracts: "Versioned Pydantic contracts: strict fields, bounded budgets, evidence ids and the error taxonomy.",
  config: "Runtime settings from the environment, including the key-to-principal map. No secrets in source.",
  errors: "Normalises model failures into the shared taxonomy with fixed messages.",
  service: "Idempotency, evidence quarantine, graph execution, persistence, audit and metrics.",
  store: "Durable runs, rounds and audit events. Every query is scoped by tenant.",
  providers: "The model adapter boundary: deterministic fixture generator and critic, and the Azure adapter.",
  graph: "The LangGraph generate, verify, decide, reflect and finish loop with per-call deadlines and retries.",
  stop_rules: "Pure stopping rules in their fixed order. Every branch is unit-tested.",
  feedback: "Turns issue codes into revision instructions that never repeat matched content.",
  verifier_base: "The shared verifier context and the fail-closed helpers every verifier uses.",
  verifier_schema: "Deterministic check that model output parses as a Draft, reporting field paths only.",
  verifier_citation: "Deterministic check that every claim cites a supplied, non-quarantined evidence id.",
  verifier_policy: "Deterministic check for absolute claims, personal identifiers and credential-like strings.",
  verifier_injection: "Deterministic check that drafts do not echo instructions or cite quarantined evidence.",
  verifier_self_critique: "Model-mediated review of the draft. It can block but never approve.",
  verifier_external: "Independent rubric, or a remote evaluator that fails closed when unreachable.",
  main: "FastAPI routes, authentication, role and tenant checks, the error envelope and OpenAPI metadata.",
};

export function Architecture() {
  return <div className="architecture" aria-label="Generate, verify, decide and reflect, with explicit stops">
    {[["01", "Generate", "Structured draft"], ["02", "Verify", "Six verifiers"], ["03", "Decide", "Stop rules"], ["04", "Reflect", "Feedback or finish"]].map(
      ([number, title, caption], index) => <div className="arch-pair" key={number}>
        <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
        {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
      </div>,
    )}
  </div>;
}

export function StopRulesFlow() {
  const rules = ["All passed?", "Deadline?", "Budget?", "Round limit?", "Issues fell?"];
  return <figure className="retry-flow card" aria-label="Stopping rules evaluated in order">
    <svg viewBox="0 0 760 170" role="img" aria-labelledby="stop-title">
      <title id="stop-title">Five stopping rules evaluated in order; any failing rule ends the loop with a named reason</title>
      <path className="flow-track" d="M70 85 H690" />
      <path className="flow-pulse" d="M70 85 H690" />
      {rules.map((label, index) => {
        const x = 70 + index * 155;
        return <g key={label}>
          <rect x={x - 56} y={62} width={112} height={46} rx={10} className={index === 0 ? "node-back" : "node-step"} />
          <text x={x} y={90} textAnchor="middle" className="svg-label">{label}</text>
        </g>;
      })}
      <path className="flow-return" d="M690 118 C690 160 70 160 70 118" />
      <text x={380} y={156} textAnchor="middle" className="svg-caption">no rule fires: reflect and run another round</text>
    </svg>
    <figcaption>Acceptance is checked first. Each later rule stops the loop with its own reason, so nothing ends silently.</figcaption>
  </figure>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P07</span>
      <h1>{page}</h1><p>Learn why a draft is checked, revised and stopped, and which checks decide.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">CHAPTER 07 / VERIFICATION</span>
        <h2>Generate.<br />Verify.<br />Reflect, within limits.</h2>
        <p>A model draft is treated as an untrusted proposal. Deterministic gates decide acceptance, a model critic and an independent rubric add signal, and explicit stop rules keep the loop bounded.</p></div>
        <ShieldCheck size={100} strokeWidth={1} /></article>
      <Architecture />
      <StopRulesFlow />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Deterministic gates decide</h2>
          <p>Schema, citation, policy and injection checks give the same verdict for the same text. A model can flag a problem, but it cannot approve a draft on its own.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Evidence is untrusted</h2>
          <p>Instruction-like evidence is quarantined before generation and recorded in the audit log. A draft that echoes it or cites it is blocked.</p></article>
        <article className="card"><Layers className="teal" /><h2>Stops are named</h2>
          <p>Accepted, escalated, no progress, budget spent, deadline reached and unknown outcome are distinct results. Each is shown with its reason.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Honest limits</h2>
          <p>Fixture mode is deterministic and offline. Live Azure was not verified here. Self-critique is weaker than the gates, and the evaluator is a rubric unless a remote one is configured.</p></article>
      </div></>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend modules, served by the API. Configuration secrets and environment files are never exposed.</p></div></div>
      <div className="tabs">{sourceModules.map((name) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>)}</div>
      <div className="code-caption">{moduleCaptions[module]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
