"use client";

import { MODE_LABEL } from "../format";
import { XRayReport } from "../xray/XRayReport";
import type { SharedReportResult } from "./sharedReportResult";

/**
 * Public read-only report: no share controls, no contact data (docs/SECURITY.md §1). A client
 * component (charts, icons); the share page still SSRs it with data loaded by loadSharedReport.
 */
export function SharedReportView({ result }: { result: SharedReportResult }) {
  if (result.kind === "invalid" || result.kind === "rate_limited") {
    return (
      <p role="alert" className="text-body text-ink-muted">
        {result.kind === "rate_limited"
          ? "Too many requests. Try again in a few minutes."
          : "This link is invalid or has been revoked."}
      </p>
    );
  }
  if (result.kind === "not_ready") {
    return <p className="text-body text-ink-muted">This report is not available yet.</p>;
  }
  const data = result.report;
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
