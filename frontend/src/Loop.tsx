import type { Phase, PlaybackStep } from "./logic";
import type { Verdict } from "./types";

const NODES: { phase: Phase; label: string; x: number; y: number }[] = [
  { phase: "generate", label: "Generate", x: 110, y: 110 },
  { phase: "verify", label: "Verify", x: 330, y: 110 },
  { phase: "reflect", label: "Reflect", x: 220, y: 230 },
];

/** Animated generate -> verify -> reflect loop. The active node pulses; CSS motion is disabled for reduced motion. */
export function ReflectionLoop({ step, verdicts, finished }: {
  step: PlaybackStep | null; verdicts: Verdict[]; finished: boolean;
}) {
  const active = step?.phase ?? null;
  return <figure className="loop-figure" aria-label="Reflection loop: generate, verify, reflect">
    <svg viewBox="0 0 440 290" role="img" aria-labelledby="loop-title" className="loop-svg">
      <title id="loop-title">Generate a draft, verify it with the checks, then reflect and revise or stop</title>
      <defs>
        <marker id="loop-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
          <path d="M0 0 L10 5 L0 10 z" className="loop-arrowhead" />
        </marker>
      </defs>
      <path className="loop-track" d="M160 110 L280 110" markerEnd="url(#loop-arrow)" />
      <path className="loop-track" d="M300 135 L250 205" markerEnd="url(#loop-arrow)" />
      <path className="loop-track loop-return" d="M190 215 C120 200 90 160 130 130" markerEnd="url(#loop-arrow)" />
      <path className={`loop-pulse ${finished ? "" : "running"}`} d="M160 110 L280 110 L250 205 L190 215 C120 200 90 160 130 130" />
      {NODES.map((node) => {
        const isActive = active === node.phase;
        return <g key={node.phase} className={`loop-node ${isActive ? "active" : ""}`} data-phase={node.phase}>
          <circle cx={node.x} cy={node.y} r={42} />
          <text x={node.x} y={node.y + 5} textAnchor="middle">{node.label}</text>
        </g>;
      })}
      <text x={220} y={282} textAnchor="middle" className="loop-caption">
        {step ? `Round ${step.round}: ${step.phase}` : finished ? "Run finished" : "Waiting for a run"}
      </text>
    </svg>
    <figcaption className="verdict-chips" aria-label="Verifier verdicts for this step">
      {verdicts.length === 0 && <span className="muted small">Verdicts appear at the verify step.</span>}
      {verdicts.map((verdict) => <span key={verdict.verifier} className={`verdict-chip ${verdict.passed ? "pass" : "fail"}`}>
        {verdict.passed ? "pass" : "fail"} · {verdict.verifier}
      </span>)}
    </figcaption>
  </figure>;
}
