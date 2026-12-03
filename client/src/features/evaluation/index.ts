// Public surface of the evaluation feature (docs/REPO_STRUCTURE.md §5.1: import via this barrel only).

export { GhostScreen } from "./ghost/GhostScreen";
export { GhostTimeline } from "./ghost/GhostTimeline";
export { LiveMetricsSidebar } from "./metrics/LiveMetricsSidebar";
export { SharedReportScreen } from "./share/SharedReportScreen";
export type { ReportSections } from "./types";
export { AnnotatedTranscript } from "./xray/AnnotatedTranscript";
export { CompetencyRadar } from "./xray/CompetencyRadar";
export { MomentOfLossCard } from "./xray/MomentOfLossCard";
export { ReportScreen } from "./xray/ReportScreen";
export { XRayReport } from "./xray/XRayReport";
