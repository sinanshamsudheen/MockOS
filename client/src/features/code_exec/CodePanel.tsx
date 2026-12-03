"use client";

import { Play, Send, X } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  type LanguageKey,
  type ProblemResponse,
  useCodeExecGetProblem,
  useCodeExecGetSubmission,
  useCodeExecListLanguages,
  useCodeExecRunCode,
  useCodeExecSubmitCode,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import { sourceKey, useEditorStore } from "@/stores/editorStore";
import { CodeEditor } from "./CodeEditor";
import { ResultsList } from "./ResultsList";
import {
  fromRealtime,
  fromSubmission,
  isFinalStatus,
  isLanguageKey,
  type ResultView,
} from "./results";

/** Poll interval while a submission is queued/running (docs/API.md §4.2). */
const POLL_MS = 1000;
const DEFAULT_LANGUAGE: LanguageKey = "python";

export type CodePanelProps = { sessionId: string };

/** Coding-round editor. Renders nothing until the store opens it (FR-CODE-1). */
export function CodePanel({ sessionId }: CodePanelProps) {
  const open = useEditorStore((s) => s.open);
  if (!open) return null;
  return <OpenCodePanel sessionId={sessionId} />;
}

function starterFor(problem: ProblemResponse, lang: LanguageKey): string {
  return problem.starter_code.find((starter) => starter.language === lang)?.code ?? "";
}

function OpenCodePanel({ sessionId }: CodePanelProps) {
  const language = useEditorStore((s) => s.language);
  const sources = useEditorStore((s) => s.sources);
  const lastResult = useEditorStore((s) => s.lastResult);
  const close = useEditorStore((s) => s.close);
  const setLanguage = useEditorStore((s) => s.setLanguage);
  const setLanguageSource = useEditorStore((s) => s.setLanguageSource);
  const setFocused = useEditorStore((s) => s.setFocused);

  const problemQuery = useCodeExecGetProblem({ path: { session_id: sessionId } });
  const languagesQuery = useCodeExecListLanguages();
  const runMutation = useCodeExecRunCode();
  const submitMutation = useCodeExecSubmitCode();

  // Latest wins: only one submission is tracked; older ids are ignored.
  const [latest, setLatest] = useState<ResultView | null>(null);
  const [entered, setEntered] = useState(false);
  const titleId = useId();
  const languageId = useId();

  const problem = problemQuery.data;
  const active: LanguageKey = isLanguageKey(language) ? language : DEFAULT_LANGUAGE;
  const languageOptions = languagesQuery.data?.languages ?? [];
  const activeName = languageOptions.find((l) => l.language === active)?.display_name ?? active;
  const value = problem
    ? (sources[sourceKey(problem.problem_id, active)] ?? starterFor(problem, active))
    : "";

  const pendingId = latest && !isFinalStatus(latest.status) ? latest.submissionId : null;
  const poll = useCodeExecGetSubmission(
    { path: { submission_id: pendingId ?? "" } },
    {
      query: {
        enabled: pendingId !== null,
        refetchInterval: (query) => {
          const status = query.state.data?.status;
          return status && isFinalStatus(status) ? false : POLL_MS;
        },
      },
    },
  );

  useEffect(() => {
    const data = poll.data;
    if (!data) return;
    setLatest((prev) =>
      prev && prev.submissionId === data.submission_id && !isFinalStatus(prev.status)
        ? fromSubmission(data)
        : prev,
    );
  }, [poll.data]);

  // RTVI code.result short-circuits polling when it arrives for the pending submission.
  useEffect(() => {
    if (!lastResult || pendingId === null || lastResult.submission_id !== pendingId) return;
    setLatest(fromRealtime(lastResult));
  }, [lastResult, pendingId]);

  // Seed the default language and each language's starter code, without overwriting drafts.
  useEffect(() => {
    if (!problem) return;
    if (language !== active) setLanguage(active);
    if (sources[sourceKey(problem.problem_id, active)] === undefined) {
      setLanguageSource(problem.problem_id, active, starterFor(problem, active));
    }
  }, [problem, active, language, sources, setLanguage, setLanguageSource]);

  // Monaco does not fire blur when the panel unmounts; keep the store truthful.
  useEffect(() => () => setFocused(false), [setFocused]);

  useEffect(() => {
    const frame = requestAnimationFrame(() => setEntered(true));
    return () => cancelAnimationFrame(frame);
  }, []);

  const evaluating = runMutation.isPending || submitMutation.isPending || pendingId !== null;
  const error = runMutation.error ?? submitMutation.error;
  const canRun = problem !== undefined && value.length > 0 && !evaluating;

  function execute(kind: "run" | "submit") {
    if (!problem) return;
    const mutation = kind === "run" ? runMutation : submitMutation;
    setLatest(null);
    mutation.mutate(
      { path: { session_id: sessionId }, body: { language: active, source: value } },
      { onSuccess: (response) => setLatest(fromSubmission(response)) },
    );
  }

  function selectLanguage(next: string) {
    if (!problem || !isLanguageKey(next)) return;
    setLanguage(next);
    setLanguageSource(
      problem.problem_id,
      next,
      sources[sourceKey(problem.problem_id, next)] ?? starterFor(problem, next),
    );
  }

  return (
    <div
      className={cn(
        "h-full w-full motion-safe:transition-transform motion-safe:duration-300 motion-safe:ease-out",
        entered ? "translate-x-0" : "-translate-x-full",
      )}
    >
      <section
        aria-labelledby={titleId}
        className="flex h-full min-h-0 flex-col border-r border-hairline bg-surface-1"
      >
        <header className="flex shrink-0 items-center justify-between gap-xs border-b border-hairline px-md py-sm">
          <div className="min-w-0">
            <h2 id={titleId} className="truncate text-body-sm font-medium text-ink">
              {problem?.title ?? "Coding round"}
            </h2>
            {problem ? <p className="text-caption text-ink-subtle">{problem.difficulty}</p> : null}
          </div>
          <Button variant="ghost" size="icon" aria-label="Close code panel" onClick={close}>
            <X />
          </Button>
        </header>

        {problemQuery.isPending ? (
          <div className="flex flex-col gap-xs p-md">
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-4 w-full" />
            <Skeleton className="h-4 w-5/6" />
          </div>
        ) : null}

        {problemQuery.isError ? (
          <div className="p-md">
            <Alert variant="destructive">
              <AlertDescription>
                Could not load the problem.{" "}
                {problemQuery.error.detail ?? problemQuery.error.message}
              </AlertDescription>
            </Alert>
          </div>
        ) : null}

        {problem ? (
          <>
            <section
              aria-label="Problem statement"
              className="max-h-[30%] shrink-0 overflow-y-auto border-b border-hairline px-md py-sm"
            >
              <p className="whitespace-pre-wrap text-body-sm text-ink-muted">
                {problem.statement_md}
              </p>
              {problem.samples.length > 0 ? (
                <div className="mt-sm flex flex-col gap-xs">
                  <h3 className="text-caption text-ink-subtle">Visible samples</h3>
                  {problem.samples.map((sample) => (
                    <div key={sample.name} className="grid grid-cols-2 gap-xs">
                      <div>
                        <p className="text-caption text-ink-subtle">{sample.name} input</p>
                        <pre className="font-mono text-mono text-ink-muted whitespace-pre-wrap">
                          {sample.stdin}
                        </pre>
                      </div>
                      <div>
                        <p className="text-caption text-ink-subtle">{sample.name} expected</p>
                        <pre className="font-mono text-mono text-ink-muted whitespace-pre-wrap">
                          {sample.expected}
                        </pre>
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}
            </section>

            <div className="flex shrink-0 flex-wrap items-center gap-xs border-b border-hairline px-md py-xs">
              <label htmlFor={languageId} className="text-caption text-ink-subtle">
                Language
              </label>
              <select
                id={languageId}
                value={active}
                onChange={(event) => selectLanguage(event.target.value)}
                className="h-9 rounded-md border border-hairline bg-surface-2 px-xs text-body-sm text-ink focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
              >
                {languageOptions.map((option) => (
                  <option key={option.language} value={option.language}>
                    {option.display_name}
                  </option>
                ))}
              </select>
              <div className="ml-auto flex items-center gap-xs">
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => execute("run")}
                  disabled={!canRun}
                >
                  <Play />
                  Run samples
                </Button>
                <Button type="button" onClick={() => execute("submit")} disabled={!canRun}>
                  <Send />
                  Submit
                </Button>
              </div>
            </div>

            <div className="flex min-h-64 flex-1 flex-col">
              <CodeEditor
                language={active}
                value={value}
                label={`Code editor, ${activeName}`}
                onChange={(next) => setLanguageSource(problem.problem_id, active, next)}
                onFocusChange={setFocused}
              />
            </div>

            <section
              aria-label="Results"
              className="max-h-[30%] shrink-0 overflow-y-auto border-t border-hairline px-md py-sm"
            >
              {error ? (
                <Alert variant="destructive" className="mb-xs">
                  <AlertDescription>
                    Could not run your code. {error.detail ?? error.message}
                  </AlertDescription>
                </Alert>
              ) : null}
              <ResultsList result={latest} evaluating={evaluating} />
            </section>
          </>
        ) : null}
      </section>
    </div>
  );
}
