"use client";

import Link from "next/link";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, useEvaluationGetGhost } from "@/lib/api";
import { GhostTimeline } from "./GhostTimeline";

type Props = { sessionId: string };

export function GhostScreen({ sessionId }: Props) {
  const ghost = useEvaluationGetGhost({ path: { session_id: sessionId } });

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
      {ghost.isPending ? (
        <output aria-live="polite" className="flex flex-col gap-md">
          <span className="sr-only">Loading Ghost Mode…</span>
          <Skeleton className="h-64 w-full" />
        </output>
      ) : null}
      {ghost.isError ? (
        <Alert variant="destructive">
          <AlertTitle>Ghost Mode is unavailable</AlertTitle>
          <AlertDescription>
            {ghost.error instanceof ApiError && ghost.error.status === 404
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
