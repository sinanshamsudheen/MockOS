import { evaluationGetSharedReport } from "@/gen/api/clients/evaluationGetSharedReport";
import { type SharedReportResult, toSharedReportResult } from "./sharedReportResult";

/**
 * Server-side load for the public share page (docs/FRONTEND.md §1: `share/[token]` is
 * server-rendered, public, no auth). Uses the Kubb-generated client function — the hook
 * variant can't run in a server component.
 */
export async function loadSharedReport(token: string): Promise<SharedReportResult> {
  try {
    const result = await evaluationGetSharedReport({ path: { token }, throwOnError: false });
    return toSharedReportResult(result.data, result.response.status);
  } catch {
    return { kind: "invalid" };
  }
}
