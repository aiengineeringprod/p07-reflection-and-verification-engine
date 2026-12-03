# ADR 0001: LangGraph for the generate, verify, decide, reflect loop

Status: accepted (2026-12-03)

## Context

The loop has conditional transitions, a terminal path for each failure class, and a stop decision
that must be testable on its own. A plain `while` loop would hide the transitions inside
control-flow code.

## Decision

Use LangGraph `StateGraph` with five nodes (`generate`, `verify`, `decide`, `reflect`, `finish`).
The stop decision is a pure function in `stop_rules.py`. The graph wires it to edges and does not
duplicate the rules.

## Consequences

- Each transition is an explicit edge. Tests drive every stop reason through the compiled graph.
- LangGraph is a runtime dependency. The loop stays small, so migrating to another orchestrator
  would change only `orchestration/graph.py`.
- Persisting graph checkpoints is not used. Run state is written to PostgreSQL at the end, and
  `in_progress` rows are reconciled as `unknown_outcome` after the stale window. Resumable
  checkpoints are deferred.
