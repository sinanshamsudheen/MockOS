import { ApiError } from "@/lib/api";

/** User-facing text for the stable problem `code`s the client switches on (docs/API.md §1). */
export function describeSessionError(error: unknown): string {
  if (!(error instanceof ApiError)) return "Something went wrong. Please try again.";
  switch (error.code) {
    case "capacity_full":
      return `All interview rooms are busy right now. Try again in ${error.retryAfterS ?? 60} seconds.`;
    case "session_already_active":
      return "You already have an interview in progress. Resume or end it first.";
    case "access_expired":
      return "Your access window has ended. Redeem a gift code to continue.";
    case "daily_limit_reached":
      return "You have reached today's interview limit. Try again tomorrow.";
    case "maintenance":
      return "Interviews are paused for maintenance. Please try again shortly.";
    default:
      return "Could not start the interview. Please try again.";
  }
}
