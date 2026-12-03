import { describe, expect, it } from "vitest";
import {
  buildPlayback, budgetPercent, fitsRequest, outcomeSentence, stopLabel, statusTone, validateEvidence, verdictSummary,
} from "./logic";
import type { EvidenceDraft, Run, RoundRecord, Verdict } from "./types";

const verdict = (name: string, passed: boolean): Verdict => ({
  verifier: name, kind: "deterministic", passed, score: passed ? 1 : 0,
  issues: passed ? [] : [{ code: "x", message: "m", severity: "blocking" }], evidence_refs: [],
});
const round = (n: number, passed: boolean): RoundRecord => ({
  round_no: n, draft: null, draft_valid: true, verdicts: [verdict("citation", passed)], passed,
  issue_count: passed ? 0 : 1, feedback: [], reflection: null, tokens_used: 10, decision: passed ? "all_verifiers_passed" : "reflect",
});
const evidence = (): EvidenceDraft[] => [{ id: "ev-1", source: "s", text: "Returns within 30 days." }];

describe("buildPlayback", () => {
  it("emits generate, verify and reflect for every recorded round, in order", () => {
    const steps = buildPlayback([round(1, false), round(2, true)]);
    expect(steps.map((s) => `${s.round}:${s.phase}`)).toEqual([
      "1:generate", "1:verify", "1:reflect", "2:generate", "2:verify", "2:reflect",
    ]);
  });

  it("returns no steps for a run that recorded no rounds", () => {
    expect(buildPlayback([])).toEqual([]);
  });

  it("attaches the round record only to the verify and reflect steps", () => {
    const steps = buildPlayback([round(1, false)]);
    expect(steps[0].record).toBeNull();
    expect(steps[1].record?.round_no).toBe(1);
  });
});

describe("validateEvidence", () => {
  it("accepts one well-formed item", () => {
    expect(validateEvidence(evidence())).toEqual([]);
  });

  it("rejects an empty list and more than eight items (boundary)", () => {
    expect(validateEvidence([])).toContain("Add at least one evidence item.");
    const nine = Array.from({ length: 9 }, (_, i) => ({ id: `ev-${i}`, source: "s", text: "t" }));
    expect(validateEvidence(nine).some((p) => p.includes("at most 8"))).toBe(true);
  });

  it("rejects bad ids, duplicate ids, blank text and control characters", () => {
    const problems = validateEvidence([
      { id: "EV-1", source: "s", text: "a" },
      { id: "dup", source: "s", text: "a" },
      { id: "dup", source: "s", text: "   " },
      { id: "ctl", source: "s", text: "bad\u0007char" },
    ]);
    expect(problems.join(" ")).toMatch(/EV-1/);
    expect(problems.join(" ")).toMatch(/more than once/);
    expect(problems.join(" ")).toMatch(/needs text/);
    expect(problems.join(" ")).toMatch(/control characters/);
  });
});

describe("request gating", () => {
  it("allows a task of exactly five characters and rejects four (boundary)", () => {
    expect(fitsRequest(evidence(), "abcde", "purpose text")).toBe(true);
    expect(fitsRequest(evidence(), "abcd", "purpose text")).toBe(false);
  });

  it("blocks submission while evidence is invalid", () => {
    expect(fitsRequest([], "a real task", "a real purpose")).toBe(false);
  });
});

describe("verdict and status presentation", () => {
  it("summarises passing and failing verifiers", () => {
    const summary = verdictSummary([verdict("schema", true), verdict("citation", false)]);
    expect(summary).toEqual({ passed: 1, total: 2, failing: ["citation"] });
  });

  it("names every known stop reason and falls back for unknown ones", () => {
    expect(stopLabel("no_progress")).toMatch(/No progress/);
    expect(stopLabel("brand_new_reason")).toBe("brand new reason");
    expect(stopLabel(null)).toBe("Still running");
  });

  it("maps statuses to tones so unknown outcomes are never shown as success", () => {
    expect(statusTone("accepted")).toBe("good");
    expect(statusTone("unknown_outcome")).toBe("bad");
    expect(statusTone("escalated")).toBe("warn");
  });

  it("explains an unknown outcome without claiming acceptance", () => {
    const run = { status: "unknown_outcome", stop_reason: "generator_unavailable", rounds_used: 0 } as Run;
    expect(outcomeSentence(run)).toMatch(/Nothing was accepted/);
  });

  it("caps the token budget gauge at 100 percent", () => {
    expect(budgetPercent({ tokens_used: 5000, token_budget: 4096 } as Run)).toBe(100);
    expect(budgetPercent({ tokens_used: 0, token_budget: 0 } as Run)).toBe(0);
  });
});

import { gradeQuiz } from "./logic";
import { quizzes } from "./knowledge-data";

describe("quiz content and grading", () => {
  it("has at least four tracks with seven questions, three options and an explanation each", () => {
    const tracks = Object.keys(quizzes);
    expect(tracks.length).toBeGreaterThanOrEqual(4);
    for (const track of tracks) {
      expect(quizzes[track]).toHaveLength(7);
      for (const question of quizzes[track]) {
        expect(question.options).toHaveLength(3);
        expect([0, 1, 2]).toContain(question.correct);
        expect(question.explanation.length).toBeGreaterThan(20);
      }
    }
  });

  it("gives full credit only when every answer is correct", () => {
    const questions = quizzes["Reflection Loop"];
    const perfect = Object.fromEntries(questions.map((q, i) => [i, q.correct]));
    expect(gradeQuiz(questions, perfect)).toEqual({ score: 7, total: 7 });
  });

  it("gives no credit for wrong or missing answers", () => {
    const questions = quizzes["Reflection Loop"];
    const wrong = Object.fromEntries(questions.map((q, i) => [i, (q.correct + 1) % 3]));
    expect(gradeQuiz(questions, wrong).score).toBe(0);
    expect(gradeQuiz(questions, {}).score).toBe(0);
  });
});
