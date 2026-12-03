import type { RequestHandler } from "msw";

// Deterministic overrides for the "interview" area. Handlers here win over the faker defaults.
// Build bodies with the Kubb faker factories (@/gen/api/mocks) + explicit fields.
export const interviewHandlers: RequestHandler[] = [];
