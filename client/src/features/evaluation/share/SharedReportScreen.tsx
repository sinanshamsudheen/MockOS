"use client";

import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, useEvaluationGetSharedReport } from "@/lib/api";
import { SharedReportView } from "./SharedReportView";
import { toSharedReportResult } from "./sharedReportResult";

type Props = { token: string };

/**
 * Client-fetched variant of the public report, used when the API is mocked in the browser
 * (MSW). Production renders SharedReportView on the server via loadSharedReport.
 */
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
  const status = shared.error instanceof ApiError ? shared.error.status : undefined;
  return <SharedReportView result={toSharedReportResult(shared.data, status)} />;
}
