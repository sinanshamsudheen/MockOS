"use client";

import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, useEvaluationGetSharedReport } from "@/lib/api";
import { MODE_LABEL } from "../format";
import { XRayReport } from "../xray/XRayReport";

type Props = { token: string };

/** Public read-only report behind a share link. No share controls, no contact data (docs/SECURITY.md §1). */
export function SharedReportScreen({ token }: Props) {
  const shared = useEvaluationGetSharedReport({ path: { token } });

  if (shared.isPending) {
    return (
      <output aria-live="polite" className="flex flex-col gap-md">
        <span className="sr-only">Loading shared report…</span>
        <Skeleton className="h-10 w-1/2" />
        <Skeleton className="h-48 w-full" />
      </output>
    );
  }

  if (shared.isError) {
    const message =
      shared.error instanceof ApiError && shared.error.status === 429
        ? "Too many requests. Try again in a few minutes."
        : "This link is invalid or has been revoked.";
    return (
      <p role="alert" className="text-body text-ink-muted">
        {message}
      </p>
    );
  }

  const data = shared.data;
  if (data.status !== "ready") {
    return <p className="text-body text-ink-muted">This report is not available yet.</p>;
  }

  const firstName = data.candidate_first_name?.trim();
  return (
    <div className="flex flex-col gap-lg">
      <p className="text-body-sm text-ink-subtle">
        {firstName ? `${firstName}’s` : "Candidate"} {MODE_LABEL[data.mode].toLowerCase()} interview
      </p>
      <XRayReport report={data} />
    </div>
  );
}
