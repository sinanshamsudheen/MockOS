import type { ContributionStatusKey } from "@/lib/api";

export const contributionStatusLabel: Record<ContributionStatusKey, string> = {
  pending: "Pending",
  accepted: "Accepted",
  rejected: "Not accepted",
  needs_review: "Queued for review",
};

export const contributionStatusClass: Record<ContributionStatusKey, string> = {
  pending: "text-ink-muted",
  accepted: "text-success",
  rejected: "text-danger",
  needs_review: "text-warning",
};
