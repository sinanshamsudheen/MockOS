import type {
  CodeResultMessage,
  LanguageKey,
  SubmissionKindKey,
  SubmissionResponse,
  SubmissionStatusKey,
} from "@/lib/api";
import { language } from "@/lib/api";

/** One normalised view of a run/submit, whichever channel it arrived on (HTTP, poll, RTVI). */
export type ResultView = {
  submissionId: string;
  kind: SubmissionKindKey;
  status: SubmissionStatusKey;
  passed: number | null;
  total: number | null;
  /** Names only for hidden tests (the server never exposes hidden inputs or outputs). */
  failing: FailingTest[];
  compileOutput: string | null;
};

export type FailingTest = { name: string; verdict: string | null };

export function isFinalStatus(status: SubmissionStatusKey): boolean {
  return status !== "queued" && status !== "running";
}

export function isLanguageKey(value: string | null): value is LanguageKey {
  return value !== null && (Object.values(language) as string[]).includes(value);
}

export function fromSubmission(response: SubmissionResponse): ResultView {
  return {
    submissionId: response.submission_id,
    kind: response.kind,
    status: response.status,
    passed: response.passed ?? null,
    total: response.total ?? null,
    failing: (response.tests ?? [])
      .filter((test) => test.verdict !== "pass")
      .map((test) => ({ name: test.name, verdict: test.verdict })),
    compileOutput: response.compile_output ?? null,
  };
}

/** RTVI `code.result` is only sent once a result is final. */
export function fromRealtime(message: CodeResultMessage): ResultView {
  return {
    submissionId: message.submission_id,
    kind: message.kind,
    status: message.status,
    passed: message.passed,
    total: message.total,
    failing: message.failing.map((name) => ({ name, verdict: null })),
    compileOutput: null,
  };
}

/** Human label for a verdict, e.g. `wrong_answer` -> "wrong answer". */
export function verdictLabel(verdict: string): string {
  return verdict.replaceAll("_", " ");
}
