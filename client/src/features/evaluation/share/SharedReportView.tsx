import type { SharedReportResponse } from "@/lib/api";
import { MODE_LABEL } from "../format";
import { XRayReport } from "../xray/XRayReport";

/** Outcome of loading a share link, independent of where it was fetched (server or client). */
export type SharedReportResult =
  | { kind: "ready"; report: SharedReportResponse }
  | { kind: "not_ready" }
  | { kind: "rate_limited" }
  | { kind: "invalid" };

/** Public read-only report. No share controls, no contact data (docs/SECURITY.md §1). */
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

export function toSharedReportResult(
  report: SharedReportResponse | undefined,
  status: number | undefined,
): SharedReportResult {
  if (report) return report.status === "ready" ? { kind: "ready", report } : { kind: "not_ready" };
  return status === 429 ? { kind: "rate_limited" } : { kind: "invalid" };
}
