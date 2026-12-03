import { describe, expect, it } from "vitest";
import type { CodeResultMessage, SubmissionResponse } from "@/lib/api";
import {
  fromRealtime,
  fromSubmission,
  isFinalStatus,
  isLanguageKey,
  verdictLabel,
} from "./results";

describe("code_exec result mapping", () => {
  it("FR-CODE-3: fromSubmission keeps only non-passing hidden test names", () => {
    const response: SubmissionResponse = {
      submission_id: "s-1",
      kind: "submit",
      status: "ok",
      passed: 1,
      total: 2,
      tests: [
        { name: "basic_pair", verdict: "pass" },
        { name: "duplicate_values", verdict: "wrong_answer" },
      ],
    };

    expect(fromSubmission(response)).toEqual({
      submissionId: "s-1",
      kind: "submit",
      status: "ok",
      passed: 1,
      total: 2,
      failing: [{ name: "duplicate_values", verdict: "wrong_answer" }],
      compileOutput: null,
    });
  });

  it("FR-CODE-3: fromRealtime maps failing names from the RTVI code.result", () => {
    const message: CodeResultMessage = {
      type: "code.result",
      submission_id: "s-2",
      kind: "run",
      passed: 0,
      total: 2,
      failing: ["sample_1"],
      status: "compile_error",
      ts_ms: 1,
    };

    expect(fromRealtime(message)).toEqual({
      submissionId: "s-2",
      kind: "run",
      status: "compile_error",
      passed: 0,
      total: 2,
      failing: [{ name: "sample_1", verdict: null }],
      compileOutput: null,
    });
  });

  it("FR-CODE-5: only queued and running are non-final", () => {
    expect(isFinalStatus("queued")).toBe(false);
    expect(isFinalStatus("running")).toBe(false);
    expect(isFinalStatus("ok")).toBe(true);
    expect(isFinalStatus("timeout")).toBe(true);
  });

  it("FR-CODE-2: isLanguageKey accepts the six supported languages only", () => {
    for (const lang of ["python", "java", "cpp", "c", "javascript", "go"]) {
      expect(isLanguageKey(lang)).toBe(true);
    }
    expect(isLanguageKey("rust")).toBe(false);
    expect(isLanguageKey(null)).toBe(false);
  });

  it("verdictLabel turns snake_case verdicts into words", () => {
    expect(verdictLabel("wrong_answer")).toBe("wrong answer");
  });
});
