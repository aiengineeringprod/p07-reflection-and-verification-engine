# ADR 0002: Deterministic gates decide; model and external signals can only block

Status: accepted (2026-12-03)

## Context

Self-critique by the generating model is cheap and useful, but it shares the generator's blind
spots. An LLM judge can also hallucinate issues or approve a wrong draft. The PRD asks for
comparison of self-critique, deterministic checks and external evaluators.

## Decision

- Acceptance requires every verifier to pass. No verifier can override another.
- Deterministic verifiers (schema, citation, policy, injection) give repeatable verdicts and are
  the strongest gate.
- Self-critique and the external evaluator are also blocking, so they can stop an answer, but a
  pass from them alone never accepts one. Their weakness is documented rather than hidden.
- Verifier crashes and unreachable evaluators fail closed.

## Consequences

- Hallucinated critique can cause extra rounds, bounded by the stop rules.
- The comparison in the PRD is answered by the per-round verdict table: a reviewer can see which
  verifier blocked each draft and whether it agreed with the others.
- Adding a verifier means one file and one registry entry; it becomes blocking by default.
