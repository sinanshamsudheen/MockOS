"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, type ReportResponse, useEvaluationGetReport } from "@/lib/api";
import { ShareControls } from "../share/ShareControls";
import { XRayReport } from "./XRayReport";

/** FR-XRAY-5: poll every 2 s until the report leaves pending/running. */
export const REPORT_POLL_INTERVAL_MS = 2000;

type Props = { sessionId: string };

type JobState = ReportResponse["status"];

export function isInProgress(status: JobState | undefined): boolean {
  return status === undefined || status === "pending" || status === "running";
}

export function ReportScreen({ sessionId }: Props) {
  const report = useEvaluationGetReport(
    { path: { session_id: sessionId } },
    {
      query: {
        refetchInterval: (query) =>
          query.state.error || !isInProgress(query.state.data?.status)
            ? false
            : REPORT_POLL_INTERVAL_MS,
      },
    },
  );

  if (report.isError) {
    return (
      <Alert variant="destructive">
        <AlertTitle>We couldn’t load this report</AlertTitle>
        <AlertDescription className="flex flex-col items-start gap-sm">
          {reportErrorMessage(report.error)}
          <Button variant="outline" size="sm" onClick={() => report.refetch()}>
            Try again
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  const data = report.data;
  if (!data || isInProgress(data.status)) {
    return <ReportProgress status={data?.status ?? "pending"} />;
  }

  if (data.status === "failed") {
    return (
      <Alert variant="destructive">
        <AlertTitle>Report generation failed</AlertTitle>
        <AlertDescription>
          We couldn’t generate this report. Try the interview again or contact support if this keeps
          happening.
        </AlertDescription>
      </Alert>
    );
  }

  const controls: ReactNode = (
    <>
      <ShareControls sessionId={sessionId} initiallyShared={data.shared ?? false} />
      <Link
        href={`/reports/${sessionId}/ghost`}
        className={buttonVariants({ variant: "outline", size: "sm" })}
      >
        Open Ghost Mode
      </Link>
    </>
  );
  return <XRayReport report={data} controls={controls} />;
}

function ReportProgress({ status }: { status: JobState }) {
  const message = status === "pending" ? "Your report is queued." : "Generating your report…";
  return (
    <output aria-live="polite" className="flex flex-col gap-md">
      <h1 className="text-headline text-ink">X-Ray report</h1>
      <p className="text-body text-ink-muted">{message} This usually takes under a minute.</p>
      <div aria-hidden="true" className="flex flex-col gap-md">
        <Skeleton className="h-8 w-1/3" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    </output>
  );
}

function reportErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 404) return "No report exists for this session.";
    if (error.status === 401) return "Sign in again to view this report.";
  }
  return "Something went wrong. Please try again.";
}
