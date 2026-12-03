import type { RequestHandler } from "msw";

// Deterministic overrides for the "voice" area. Handlers here win over the faker defaults.
// Build bodies with the Kubb faker factories (@/gen/api/mocks) + explicit fields.
export const voiceHandlers: RequestHandler[] = [];
