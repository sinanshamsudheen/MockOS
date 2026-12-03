import type { SharedReportResponse } from "@/lib/api";

/** Outcome of loading a share link, independent of where it was fetched (server or client). */
export type SharedReportResult =
  | { kind: "ready"; report: SharedReportResponse }
  | { kind: "not_ready" }
  | { kind: "rate_limited" }
  | { kind: "invalid" };

export function toSharedReportResult(
  report: SharedReportResponse | undefined,
  status: number | undefined,
): SharedReportResult {
  if (report) return report.status === "ready" ? { kind: "ready", report } : { kind: "not_ready" };
  return status === 429 ? { kind: "rate_limited" } : { kind: "invalid" };
}
