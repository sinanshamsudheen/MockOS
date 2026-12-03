import type { AnnotatedTurn, MomentOfLoss, Radar, ReportMetrics, ReportNarrative } from "@/lib/api";

/**
 * The report sections shared by the owner's ReportResponse and the public SharedReportResponse,
 * so one presentational XRayReport serves both (docs/SECURITY.md §1: no contact data here).
 */
export type ReportSections = {
  annotated_transcript?: AnnotatedTurn[] | null;
  metrics?: ReportMetrics | null;
  moment_of_loss?: MomentOfLoss | null;
  narrative?: ReportNarrative | null;
  radar?: Radar | null;
};
