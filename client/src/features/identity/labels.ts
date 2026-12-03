import type { BranchKey, InterviewModeKey, SessionStatusKey } from "@/lib/api";

export const branchLabel: Record<BranchKey, string> = {
  cs: "CS",
  ece: "ECE",
  mech: "Mech",
  other: "Other",
};

export const modeLabel: Record<InterviewModeKey, string> = {
  full_panel: "Full Panel",
  focus: "Focus",
  company: "Company",
  branch: "Branch",
  blitz: "Blitz",
};

export const sessionStatusLabel: Record<SessionStatusKey, string> = {
  created: "Not started",
  active: "In progress",
  ended: "Report ready",
  interrupted: "Interrupted",
  failed: "Failed",
};
