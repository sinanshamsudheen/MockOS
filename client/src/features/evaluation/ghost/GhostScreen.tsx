"use client";

import Link from "next/link";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, useEvaluationGetGhost, useEvaluationGetReport } from "@/lib/api";
import { isInProgress, REPORT_POLL_INTERVAL_MS } from "../xray/ReportScreen";
import { GhostTimeline } from "./GhostTimeline";

type Props = { sessionId: string };

export function GhostScreen({ sessionId }: Props) {
  const path = { path: { session_id: sessionId } };
  // Same query as the X-Ray report (shared cache, no extra request): Ghost Mode waits for it and
  // polls on the same 2 s cadence (docs/FRONTEND.md §8).
  const report = useEvaluationGetReport(path, {
    query: {
      refetchInterval: (query) =>
        query.state.error || !isInProgress(query.state.data?.status)
          ? false
          : REPORT_POLL_INTERVAL_MS,
    },
  });
  const reportDone = report.data !== undefined && !isInProgress(report.data.status);
  const ghost = useEvaluationGetGhost(path, { query: { enabled: reportDone } });
  const failure = report.error ?? (reportDone ? ghost.error : null);

  return (
    <div className="flex flex-col gap-lg">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <h1 className="text-headline text-ink">Ghost Mode</h1>
        <Link
          href={`/reports/${sessionId}`}
          className="text-body-sm text-primary underline-offset-4 hover:underline"
        >
          Back to X-Ray report
        </Link>
      </header>
      {!reportDone && !report.isError ? (
        <p aria-live="polite" className="text-body text-ink-muted">
          Ghost Mode opens when the report is ready.
        </p>
      ) : null}
      {reportDone && ghost.isPending ? (
        <output aria-live="polite" className="flex flex-col gap-md">
          <span className="sr-only">Loading Ghost Mode…</span>
          <Skeleton className="h-64 w-full" />
        </output>
      ) : null}
      {failure ? (
        <Alert variant="destructive">
          <AlertTitle>Ghost Mode is unavailable</AlertTitle>
          <AlertDescription>
            {failure instanceof ApiError && failure.status === 404
              ? "No Ghost Mode data exists for this session."
              : "Something went wrong loading Ghost Mode."}
          </AlertDescription>
        </Alert>
      ) : null}
      {ghost.data ? (
        <GhostTimeline
          transcript={ghost.data.transcript}
          thoughtEvents={ghost.data.thought_events}
          momentOfLossTMs={ghost.data.moment_of_loss_t_ms}
        />
      ) : null}
    </div>
  );
}
