import type { RequestHandler } from "msw";
import { interviewCreateSessionHandler } from "@/gen/api/handlers/interviewCreateSessionHandler";
import { interviewEndSessionHandler } from "@/gen/api/handlers/interviewEndSessionHandler";
import { interviewGetSessionHandler } from "@/gen/api/handlers/interviewGetSessionHandler";
import { interviewListModesHandler } from "@/gen/api/handlers/interviewListModesHandler";
import type { ModesResponse } from "@/gen/api/types/ModesResponse";
import type { SessionDetail } from "@/gen/api/types/SessionDetail";
import { env } from "@/lib/env";
import { MOCK_SESSION_ID } from "../fixtures";

// Deterministic overrides for the "interview" area. Handlers here win over the faker defaults.
const baseURL = env.NEXT_PUBLIC_API_BASE_URL;

export const MOCK_MODES: ModesResponse = {
  branches: ["cs", "ece", "mech"],
  companies: [{ slug: "acme", name: "Acme", branches: ["cs"], tracks: ["backend"] }],
  modes: [
    {
      mode: "full_panel",
      label: "Full Panel",
      agents: ["technical", "hr", "stress"],
      min_minutes: 45,
      max_minutes: 60,
    },
    {
      mode: "focus",
      label: "Focus",
      agents: ["technical"],
      min_minutes: 15,
      max_minutes: 20,
      focus_topics: ["dsa", "hr", "system_design"],
    },
    {
      mode: "company",
      label: "Company",
      agents: ["technical", "hr", "stress"],
      min_minutes: 30,
      max_minutes: 45,
      requires_company: true,
    },
    {
      mode: "branch",
      label: "Branch",
      agents: ["technical", "hr"],
      min_minutes: 30,
      max_minutes: 45,
    },
    {
      mode: "blitz",
      label: "Blitz",
      agents: ["technical", "stress"],
      min_minutes: 20,
      max_minutes: 20,
    },
  ],
};

const MOCK_EXPIRES_AT = "2030-01-01T00:00:00Z";

function sessionDetail(status: SessionDetail["status"]): SessionDetail {
  return {
    id: MOCK_SESSION_ID,
    status,
    mode: "full_panel",
    branch: "cs",
    company_slug: null,
    focus_topic: null,
    phase: null,
    can_resume: status === "interrupted",
    created_at: "2030-01-01T00:00:00Z",
    started_at: "2030-01-01T00:00:00Z",
    ended_at: status === "ended" ? "2030-01-01T00:30:00Z" : null,
    expires_at: MOCK_EXPIRES_AT,
    duration_ms: null,
  };
}

export const interviewHandlers: RequestHandler[] = [
  interviewListModesHandler(MOCK_MODES, { baseURL }),
  interviewCreateSessionHandler(
    { session_id: MOCK_SESSION_ID, ice_servers: [], expires_at: MOCK_EXPIRES_AT },
    { baseURL },
  ),
  interviewGetSessionHandler(sessionDetail("active"), { baseURL }),
  interviewEndSessionHandler(sessionDetail("ended"), { baseURL }),
];
