import type { RequestHandler } from "msw";
import {
  identityDeleteAccountHandler,
  identityDeleteAccountHandlerResponse204,
  identityDeleteResumeHandler,
  identityDeleteResumeHandlerResponse204,
  identityGetMeHandler,
  identityGetResumeHandler,
  identityRedeemGiftCodeHandler,
  identityRedeemGiftCodeHandlerResponse200,
  identityRedeemGiftCodeHandlerResponse404,
  identityUpdateConsentHandler,
  identityUpdateConsentHandlerResponse200,
  identityUpdateProfileHandler,
  identityUpdateProfileHandlerResponse200,
  identityUploadResumeHandler,
  interviewListSessionsHandler,
} from "@/gen/api/handlers";
import { createAccessWindow } from "@/gen/api/mocks/createAccessWindow";
import { createConsentResponse } from "@/gen/api/mocks/createConsentResponse";
import { createMeResponse } from "@/gen/api/mocks/createMeResponse";
import { createProblem } from "@/gen/api/mocks/createProblem";
import { createProfile } from "@/gen/api/mocks/createProfile";
import { createResumeResponse } from "@/gen/api/mocks/createResumeResponse";
import { createResumeUploadResponse } from "@/gen/api/mocks/createResumeUploadResponse";
import { createSessionSummary } from "@/gen/api/mocks/createSessionSummary";
import type { MeResponse } from "@/gen/api/types/MeResponse";
import { env } from "@/lib/env";
import { MOCK_SESSION_ID, MOCK_USER_ID } from "@/mocks/fixtures";

// Deterministic overrides for the "identity" area. Handlers here win over the faker defaults.
// Build bodies with the Kubb faker factories (@/gen/api/mocks) + explicit fields.

const opts = { baseURL: env.NEXT_PUBLIC_API_BASE_URL };
const ACCESS_UNTIL = "2027-06-01T00:00:00.000Z";
const ACCESS_UNTIL_AFTER_GIFT = "2027-12-31T00:00:00.000Z";
const CREATED_AT = "2026-11-20T10:00:00.000Z";
const RESUME_ID = "00000000-0000-4000-8000-0000000000e1";
const GIFT_CODE_INVALID = "MOCK-INVALID";

/** Default signed-in candidate: onboarding complete, corpus consent off, not admin, access open. */
export function buildMe(overrides: Partial<MeResponse> = {}): MeResponse {
  return createMeResponse({
    access: createAccessWindow({ access_until: ACCESS_UNTIL, has_access: true }),
    email: "asha@example.test",
    onboarding_complete: true,
    profile: createProfile({
      access_until: ACCESS_UNTIL,
      branch: "cs",
      college: "Sample Institute of Technology",
      corpus_consent: false,
      corpus_consent_at: null,
      full_name: "Asha",
      graduation_year: 2027,
      is_admin: false,
      placed_company: null,
      target_companies: ["northwind-labs"],
      user_id: MOCK_USER_ID,
    }),
    user_id: MOCK_USER_ID,
    ...overrides,
  });
}

export const identityHandlers: RequestHandler[] = [
  identityGetMeHandler(buildMe(), opts),

  identityUpdateProfileHandler(async ({ request }) => {
    const body = await request.json();
    return identityUpdateProfileHandlerResponse200(
      buildMe({
        onboarding_complete: true,
        profile: createProfile({
          access_until: ACCESS_UNTIL,
          branch: body.branch,
          college: body.college ?? null,
          corpus_consent: false,
          corpus_consent_at: null,
          full_name: body.full_name,
          graduation_year: body.graduation_year ?? null,
          is_admin: false,
          placed_company: body.placed_company ?? null,
          target_companies: body.target_companies ?? [],
          user_id: MOCK_USER_ID,
        }),
      }),
    );
  }, opts),

  identityUpdateConsentHandler(async ({ request }) => {
    const body = await request.json();
    return identityUpdateConsentHandlerResponse200(
      createConsentResponse({
        corpus_consent: body.corpus_consent,
        corpus_consent_at: body.corpus_consent ? CREATED_AT : null,
      }),
    );
  }, opts),

  identityUploadResumeHandler(
    createResumeUploadResponse({ parse_status: "pending", resume_id: RESUME_ID }),
    opts,
  ),

  identityGetResumeHandler(
    createResumeResponse({
      created_at: CREATED_AT,
      parse_status: "ready",
      parsed: { skills: ["TypeScript", "PostgreSQL"], projects: [], experience: [], summary: null },
      resume_id: RESUME_ID,
    }),
    opts,
  ),

  identityDeleteResumeHandler(() => identityDeleteResumeHandlerResponse204(), opts),

  identityDeleteAccountHandler(() => identityDeleteAccountHandlerResponse204(), opts),

  identityRedeemGiftCodeHandler(async ({ request }) => {
    const body = await request.json();
    if (body.code === GIFT_CODE_INVALID) {
      return identityRedeemGiftCodeHandlerResponse404(
        createProblem({
          code: "gift_code_invalid",
          detail: "This gift code is not valid.",
          status: 404,
          title: "Gift code not found",
        }),
      );
    }
    return identityRedeemGiftCodeHandlerResponse200({ access_until: ACCESS_UNTIL_AFTER_GIFT });
  }, opts),

  interviewListSessionsHandler(
    {
      items: [
        createSessionSummary({
          branch: "cs",
          company_slug: "northwind-labs",
          created_at: CREATED_AT,
          duration_ms: 1_800_000,
          id: MOCK_SESSION_ID,
          mode: "full_panel",
          status: "ended",
        }),
        createSessionSummary({
          branch: "cs",
          company_slug: null,
          created_at: "2026-11-25T09:00:00.000Z",
          duration_ms: null,
          id: "00000000-0000-4000-8000-0000000000a2",
          mode: "focus",
          status: "created",
        }),
        createSessionSummary({
          branch: "cs",
          company_slug: "northwind-labs",
          created_at: "2026-11-10T09:00:00.000Z",
          duration_ms: 600_000,
          id: "00000000-0000-4000-8000-0000000000a3",
          mode: "company",
          status: "failed",
        }),
      ],
      next_cursor: null,
    },
    opts,
  ),
];
