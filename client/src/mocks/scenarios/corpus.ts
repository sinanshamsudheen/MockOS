import type { RequestHandler } from "msw";
import {
  corpusCreateContributionHandler,
  corpusCreateContributionHandlerResponse201,
  corpusDecideContributionHandler,
  corpusDecideContributionHandlerResponse200,
  corpusDeleteQuestionHandler,
  corpusDeleteQuestionHandlerResponse204,
  corpusListContributionsHandler,
  corpusListQuestionsHandler,
  corpusListReviewContributionsHandler,
  corpusListReviewContributionsHandlerResponse200,
  corpusUpdateQuestionHandler,
  corpusUpdateQuestionHandlerResponse200,
} from "@/gen/api/handlers";
import { createAdminContribution } from "@/gen/api/mocks/createAdminContribution";
import { createAdminContributionPage } from "@/gen/api/mocks/createAdminContributionPage";
import { createContributionAssessment } from "@/gen/api/mocks/createContributionAssessment";
import { createContributionPage } from "@/gen/api/mocks/createContributionPage";
import { createContributionResponse } from "@/gen/api/mocks/createContributionResponse";
import { createQuestion } from "@/gen/api/mocks/createQuestion";
import { createQuestionPage } from "@/gen/api/mocks/createQuestionPage";
import { env } from "@/lib/env";

// Deterministic overrides for the "corpus" area. Handlers here win over the faker defaults.
// Build bodies with the Kubb faker factories (@/gen/api/mocks) + explicit fields.

const opts = { baseURL: env.NEXT_PUBLIC_API_BASE_URL };
const CREATED_AT = "2026-11-20T10:00:00.000Z";
const CONTRIBUTION_ID_ACCEPTED = "00000000-0000-4000-8000-0000000000c1";
const CONTRIBUTION_ID_REVIEW_A = "00000000-0000-4000-8000-0000000000c2";
const CONTRIBUTION_ID_REVIEW_B = "00000000-0000-4000-8000-0000000000c3";
export const MOCK_GIFT_CODE = "GIFT-2WK-MOCK";

const reviewAssessment = createContributionAssessment({
  company_slug: "northwind-labs",
  completeness: 0.7,
  feedback: "Round details are clear; add more specifics on the coding prompt.",
  questions: ["Reverse a linked list in place", "Explain a race condition you debugged"],
  round_type: "technical",
  specificity: 0.6,
});

const reviewQueue = [
  createAdminContribution({
    assessment: reviewAssessment,
    company_slug: "northwind-labs",
    contribution_id: CONTRIBUTION_ID_REVIEW_A,
    created_at: CREATED_AT,
    raw_text: "Round 1 was a 45 minute DSA round: reverse a linked list, then discuss complexity.",
    reviewed_at: null,
    round_type: "technical",
    status: "needs_review",
  }),
  createAdminContribution({
    assessment: null,
    company_slug: "contoso-mobility",
    contribution_id: CONTRIBUTION_ID_REVIEW_B,
    created_at: CREATED_AT,
    raw_text: "HR round asked about relocation and a time I disagreed with my manager.",
    reviewed_at: null,
    round_type: "hr",
    status: "needs_review",
  }),
];

const questionBank = [
  createQuestion({
    branch: "cs",
    company_slug: "northwind-labs",
    created_at: CREATED_AT,
    difficulty: "medium",
    frequency: 12,
    id: "00000000-0000-4000-8000-0000000000d1",
    prompt: "Reverse a singly linked list in place and state its complexity.",
    reference_notes: "Iterative pointer swap; O(n) time, O(1) space.",
    round_type: "technical",
    source: "curated",
    topic: "linked lists",
    verified: true,
    year: 2026,
  }),
  createQuestion({
    branch: null,
    company_slug: null,
    created_at: CREATED_AT,
    difficulty: "easy",
    frequency: 3,
    id: "00000000-0000-4000-8000-0000000000d2",
    prompt: "Tell me about a time you disagreed with your manager.",
    reference_notes: null,
    round_type: "hr",
    source: "contribution",
    topic: "behavioural",
    verified: false,
    year: null,
  }),
];

export const corpusHandlers: RequestHandler[] = [
  corpusCreateContributionHandler(async ({ request }) => {
    const body = await request.json();
    return corpusCreateContributionHandlerResponse201(
      createContributionResponse({
        company_slug: body.company_slug,
        contribution_id: CONTRIBUTION_ID_ACCEPTED,
        created_at: CREATED_AT,
        feedback: null,
        gift_code: MOCK_GIFT_CODE,
        round_type: body.round_type,
        status: "accepted",
      }),
    );
  }, opts),

  corpusListContributionsHandler(
    createContributionPage({
      items: [
        createContributionResponse({
          company_slug: "northwind-labs",
          contribution_id: CONTRIBUTION_ID_ACCEPTED,
          created_at: CREATED_AT,
          feedback: null,
          gift_code: MOCK_GIFT_CODE,
          round_type: "technical",
          status: "accepted",
        }),
        createContributionResponse({
          company_slug: "contoso-mobility",
          contribution_id: CONTRIBUTION_ID_REVIEW_B,
          created_at: CREATED_AT,
          feedback: null,
          gift_code: null,
          round_type: "hr",
          status: "needs_review",
        }),
      ],
      next_cursor: null,
    }),
    opts,
  ),

  corpusListReviewContributionsHandler(({ request }) => {
    const status = new URL(request.url).searchParams.get("status");
    const items = reviewQueue.filter((item) => status === null || item.status === status);
    return corpusListReviewContributionsHandlerResponse200(
      createAdminContributionPage({ items, next_cursor: null }),
    );
  }, opts),

  corpusDecideContributionHandler(async ({ params, request }) => {
    const body = await request.json();
    return corpusDecideContributionHandlerResponse200(
      createAdminContribution({
        assessment: reviewAssessment,
        company_slug: "northwind-labs",
        contribution_id: params.contribution_id ?? "",
        created_at: CREATED_AT,
        raw_text:
          "Round 1 was a 45 minute DSA round: reverse a linked list, then discuss complexity.",
        reviewed_at: CREATED_AT,
        round_type: "technical",
        status: body.decision === "accept" ? "accepted" : "rejected",
      }),
    );
  }, opts),

  corpusListQuestionsHandler(createQuestionPage({ items: questionBank, next_cursor: null }), opts),

  corpusUpdateQuestionHandler(async ({ params, request }) => {
    const body = await request.json();
    return corpusUpdateQuestionHandlerResponse200(
      createQuestion({
        branch: body.branch ?? null,
        company_slug: body.company_slug ?? null,
        created_at: CREATED_AT,
        difficulty: body.difficulty,
        frequency: 0,
        id: params.question_id ?? "",
        prompt: body.prompt,
        reference_notes: body.reference_notes ?? null,
        round_type: body.round_type,
        source: "curated",
        topic: body.topic,
        verified: body.verified ?? false,
        year: body.year ?? null,
      }),
    );
  }, opts),

  corpusDeleteQuestionHandler(() => corpusDeleteQuestionHandlerResponse204(), opts),
];
