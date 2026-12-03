import type { RequestHandler } from "msw";
import { createHandlers } from "@/gen/api/handlers/handlers";
import { env } from "@/lib/env";
import { code_execHandlers } from "./scenarios/code_exec";
import { corpusHandlers } from "./scenarios/corpus";
import { evaluationHandlers } from "./scenarios/evaluation";
import { identityHandlers } from "./scenarios/identity";
import { interviewHandlers } from "./scenarios/interview";
import { voiceHandlers } from "./scenarios/voice";

const baseURL = env.NEXT_PUBLIC_API_BASE_URL;

/** Scenario overrides first (MSW uses the first matching handler), then Kubb faker defaults. */
export const handlers: RequestHandler[] = [
  ...identityHandlers,
  ...interviewHandlers,
  ...voiceHandlers,
  ...code_execHandlers,
  ...evaluationHandlers,
  ...corpusHandlers,
  ...createHandlers({ baseURL }),
];

export { baseURL as mockBaseURL };
