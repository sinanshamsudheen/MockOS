"use client";

import { CircleAlert, CircleCheck, CircleX, Clock, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { isFinalStatus, type ResultView, verdictLabel } from "./results";

export type ResultsListProps = {
  result: ResultView | null;
  /** True while a run/submit is in flight; the editor and conversation stay usable. */
  evaluating: boolean;
};

const KIND_LABEL = {
  run: "Run · visible samples",
  submit: "Submit · hidden tests",
} as const;

type Outcome = { label: string; tone: string; icon: ReactNode };

function outcomeOf(result: ResultView): Outcome {
  const icon = (Icon: typeof CircleCheck, tone: string) => (
    <Icon aria-hidden className={cn("size-4", tone)} />
  );
  switch (result.status) {
    case "ok": {
      const allPassed = result.total !== null && result.passed === result.total;
      return allPassed
        ? {
            label: "All tests passed",
            tone: "text-success",
            icon: icon(CircleCheck, "text-success"),
          }
        : { label: "Some tests failed", tone: "text-danger", icon: icon(CircleX, "text-danger") };
    }
    case "compile_error":
      return { label: "Compile error", tone: "text-danger", icon: icon(CircleX, "text-danger") };
    case "runtime_error":
      return { label: "Runtime error", tone: "text-danger", icon: icon(CircleX, "text-danger") };
    case "timeout":
      return {
        label: "Time limit exceeded",
        tone: "text-warning",
        icon: icon(Clock, "text-warning"),
      };
    case "execution_failed":
      return {
        label: "Execution failed",
        tone: "text-warning",
        icon: icon(CircleAlert, "text-warning"),
      };
    default:
      return { label: "Evaluating", tone: "text-ink-muted", icon: null };
  }
}

/** Results of the latest run/submit. Status is always an icon plus a text label. */
export function ResultsList({ result, evaluating }: ResultsListProps) {
  if (evaluating || (result !== null && !isFinalStatus(result.status))) {
    return (
      <output aria-live="polite" className="flex items-center gap-xs text-body-sm text-ink-muted">
        <LoaderCircle aria-hidden className="size-4 animate-spin motion-reduce:animate-none" />
        Evaluating your code… you can keep editing and talking.
      </output>
    );
  }

  if (result === null) {
    return (
      <p className="text-body-sm text-ink-subtle">
        Run checks your visible samples. Submit checks the hidden tests.
      </p>
    );
  }

  const outcome = outcomeOf(result);
  return (
    <section aria-label="Latest result" className="flex flex-col gap-xs">
      <header className="flex flex-wrap items-center gap-x-sm gap-y-xxs">
        <span className="text-caption text-ink-subtle">{KIND_LABEL[result.kind]}</span>
        <span className={cn("flex items-center gap-1.5 text-body-sm font-medium", outcome.tone)}>
          {outcome.icon}
          {outcome.label}
        </span>
        {result.passed !== null && result.total !== null ? (
          <span className="font-mono text-mono text-ink-muted">
            {result.passed}/{result.total} passed
          </span>
        ) : null}
      </header>

      {result.failing.length > 0 ? (
        <div>
          <h3 className="text-caption text-ink-subtle">Failing tests</h3>
          <ul aria-label="Failing tests" className="mt-xxs flex flex-col gap-xxs">
            {result.failing.map((test) => (
              <li
                key={test.name}
                className="flex items-center justify-between gap-xs rounded-md border border-hairline px-xs py-xxs"
              >
                <span className="font-mono text-mono text-ink">{test.name}</span>
                {test.verdict ? (
                  <span className="text-caption text-danger">{verdictLabel(test.verdict)}</span>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {result.compileOutput ? (
        <pre className="max-h-24 overflow-auto rounded-md bg-surface-2 p-xs font-mono text-mono text-ink-muted whitespace-pre-wrap">
          {result.compileOutput}
        </pre>
      ) : null}
    </section>
  );
}
