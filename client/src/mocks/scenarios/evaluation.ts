import type { RequestHandler } from "msw";
import {
  evaluationCreateShareHandler,
  evaluationGetGhostHandler,
  evaluationGetReportHandler,
  evaluationGetSharedReportHandler,
  evaluationRevokeShareHandler,
} from "@/gen/api/handlers";
import { createGhostResponse } from "@/gen/api/mocks/createGhostResponse";
import { createReportResponse } from "@/gen/api/mocks/createReportResponse";
import { createSharedReportResponse } from "@/gen/api/mocks/createSharedReportResponse";
import { createShareResponse } from "@/gen/api/mocks/createShareResponse";
import type { AnnotatedTurn } from "@/gen/api/types/AnnotatedTurn";
import type { FillerCount } from "@/gen/api/types/FillerCount";
import type { GhostResponse } from "@/gen/api/types/GhostResponse";
import type { MomentOfLoss } from "@/gen/api/types/MomentOfLoss";
import type { Radar } from "@/gen/api/types/Radar";
import type { ReportResponse } from "@/gen/api/types/ReportResponse";
import type { SharedReportResponse } from "@/gen/api/types/SharedReportResponse";
import type { TextSpan } from "@/gen/api/types/TextSpan";
import type { ThoughtEvent } from "@/gen/api/types/ThoughtEvent";
import { env } from "@/lib/env";
import { MOCK_SHARE_TOKEN } from "../fixtures";

// Deterministic overrides for the "evaluation" area (FR-XRAY-1..6, FR-GHOST-1..3).
// Every field is explicit; nothing depends on faker output.

const baseURL = env.NEXT_PUBLIC_API_BASE_URL;

/** Character offsets (end exclusive) of `phrase` inside `text`. */
function span(text: string, phrase: string): TextSpan {
  const start = text.indexOf(phrase);
  if (start < 0) throw new Error(`mock filler "${phrase}" not found in turn text`);
  return { start, end: start + phrase.length };
}

const TURN_TEXT = {
  intro: "Welcome. Let's start with a warm-up: how would you design a URL shortener?",
  c2: "A URL shortener maps a short key to a long URL. I would hash the URL and store it in a key-value store with a base62 id.",
  t3: "Good. How do you avoid collisions when two requests produce the same hash?",
  c4: "Um, I think we could, like, check the database and retry if it exists.",
  s5: "That's vague. Walk me through the retry cost at a million writes a day.",
  c6: "I'm not sure, I guess we would just cache everything in Redis.",
  s7: "Cache everything? What about invalidation?",
  c8: "Redis with TTL-based expiry plus write-through invalidation on updates. I'd measure the hit ratio first.",
  h9: "Thanks. Tell me about a time you disagreed with a teammate.",
  c10: "Basically we had a disagreement about the schema and I, uh, pushed back with data.",
  h11: "Would you do anything differently?",
  c12: "I'd run a design review earlier and write down the trade-offs.",
} as const;

/** Annotated transcript shared by the report and Ghost Mode (ms are session-relative). */
export const MOCK_TURNS: AnnotatedTurn[] = [
  {
    seq: 1,
    speaker: "technical",
    phase: "intro",
    start_ms: 0,
    end_ms: 6200,
    text: TURN_TEXT.intro,
    color: null,
    quality: null,
    interrupted: false,
    filler_spans: [],
  },
  {
    seq: 2,
    speaker: "candidate",
    phase: "core",
    start_ms: 6600,
    end_ms: 19000,
    text: TURN_TEXT.c2,
    color: "green",
    quality: 0.86,
    interrupted: false,
    filler_spans: [],
  },
  {
    seq: 3,
    speaker: "technical",
    phase: "core",
    start_ms: 19500,
    end_ms: 23000,
    text: TURN_TEXT.t3,
    color: null,
    quality: null,
    interrupted: false,
    filler_spans: [],
  },
  {
    seq: 4,
    speaker: "candidate",
    phase: "core",
    start_ms: 23400,
    end_ms: 34500,
    text: TURN_TEXT.c4,
    color: "yellow",
    quality: 0.62,
    interrupted: false,
    filler_spans: [span(TURN_TEXT.c4, "Um"), span(TURN_TEXT.c4, "like")],
  },
  {
    seq: 5,
    speaker: "stress",
    phase: "core",
    start_ms: 35000,
    end_ms: 39000,
    text: TURN_TEXT.s5,
    color: null,
    quality: null,
    interrupted: false,
    filler_spans: [],
  },
  {
    seq: 6,
    speaker: "candidate",
    phase: "core",
    start_ms: 39500,
    end_ms: 49000,
    text: TURN_TEXT.c6,
    color: "red",
    quality: 0.29,
    interrupted: true,
    filler_spans: [span(TURN_TEXT.c6, "I guess")],
  },
  {
    seq: 7,
    speaker: "stress",
    phase: "core",
    start_ms: 49200,
    end_ms: 53000,
    text: TURN_TEXT.s7,
    color: null,
    quality: null,
    interrupted: false,
    filler_spans: [],
  },
  {
    seq: 8,
    speaker: "candidate",
    phase: "core",
    start_ms: 53400,
    end_ms: 66000,
    text: TURN_TEXT.c8,
    color: "green",
    quality: 0.84,
    interrupted: false,
    filler_spans: [],
  },
  {
    seq: 9,
    speaker: "hr",
    phase: "hr",
    start_ms: 66500,
    end_ms: 70000,
    text: TURN_TEXT.h9,
    color: null,
    quality: null,
    interrupted: false,
    filler_spans: [],
  },
  {
    seq: 10,
    speaker: "candidate",
    phase: "hr",
    start_ms: 70400,
    end_ms: 84000,
    text: TURN_TEXT.c10,
    color: "yellow",
    quality: 0.66,
    interrupted: false,
    filler_spans: [span(TURN_TEXT.c10, "Basically"), span(TURN_TEXT.c10, "uh")],
  },
  {
    seq: 11,
    speaker: "hr",
    phase: "hr",
    start_ms: 84500,
    end_ms: 88000,
    text: TURN_TEXT.h11,
    color: null,
    quality: null,
    interrupted: false,
    filler_spans: [],
  },
  {
    seq: 12,
    speaker: "candidate",
    phase: "closing",
    start_ms: 88400,
    end_ms: 100000,
    text: TURN_TEXT.c12,
    color: "green",
    quality: 0.9,
    interrupted: false,
    filler_spans: [],
  },
];

/** Derived from the turns so counts and highlights can never disagree. */
function fillerTotals(turns: AnnotatedTurn[]): FillerCount[] {
  const counts = new Map<string, number>();
  for (const turn of turns) {
    for (const s of turn.filler_spans ?? []) {
      const phrase = turn.text.slice(s.start, s.end);
      counts.set(phrase, (counts.get(phrase) ?? 0) + 1);
    }
  }
  return [...counts].map(([phrase, count]) => ({ phrase, count }));
}

const FILLERS = fillerTotals(MOCK_TURNS);
const FILLER_COUNT = FILLERS.reduce((sum, f) => sum + f.count, 0);

export const MOCK_RADAR: Radar = {
  baseline_label: "Senior backend baseline",
  axes: [
    {
      axis: "technical_depth",
      score: 0.78,
      baseline: 0.7,
      justification: "Explained hashing and key-value storage with concrete trade-offs.",
    },
    {
      axis: "problem_decomposition",
      score: 0.65,
      baseline: 0.68,
      justification:
        "Broke the shortener into keys, storage and expiry, but skipped load estimates.",
    },
    {
      axis: "communication_clarity",
      score: 0.58,
      baseline: 0.75,
      justification: "Hedged and filled pauses under pressure, so key claims were less direct.",
    },
    {
      axis: "pressure_handling",
      score: 0.44,
      baseline: 0.62,
      justification: "Stalled after the stress interrupt on retry cost, then recovered on Redis.",
    },
    {
      axis: "cultural_fit",
      score: 0.72,
      baseline: 0.66,
      justification: "Reflected openly on a disagreement and described using data to resolve it.",
    },
    {
      axis: "structured_thinking",
      score: 0.7,
      baseline: 0.72,
      justification: "Answers followed a clear order, with the design review idea as a close.",
    },
  ],
};

export const MOCK_MOMENT_OF_LOSS: MomentOfLoss = {
  seq: 6,
  t_ms: 39500,
  sentence: TURN_TEXT.c6,
  quality_before: 0.62,
  quality_after: 0.29,
  drop: 0.33,
  next_agent: "stress",
  next_agent_action: "Stress Tester challenged the invalidation story at 49.3 s.",
};

export const MOCK_REPORT: ReportResponse = createReportResponse({
  session_id: "00000000-0000-4000-8000-0000000000a1",
  status: "ready",
  shared: false,
  history_incomplete: false,
  metrics: {
    confidence_score: 0.71,
    filler_count: FILLER_COUNT,
    fillers: FILLERS,
    technical_accuracy_pct: 74,
    pace_wpm: 138,
    pace_target_min_wpm: 120,
    pace_target_max_wpm: 150,
    pace_wpm_variance: 14.2,
    pause_count: 9,
    avg_pause_ms: 640,
    longest_pause_ms: 2100,
    hesitation_count: 4,
  },
  radar: MOCK_RADAR,
  moment_of_loss: MOCK_MOMENT_OF_LOSS,
  narrative: {
    summary:
      "Strong start on hashing and storage. Confidence dropped under the stress interrupt on retry cost, then recovered on caching and invalidation.",
    strengths: [
      "Explained the key-value design with a clear base62 id scheme.",
      "Recovered quickly with a concrete Redis and TTL plan.",
    ],
    improvements: [
      "Replace hedges such as 'I guess' with a stated position.",
      "Estimate write volume before choosing a collision strategy.",
    ],
  },
  annotated_transcript: MOCK_TURNS,
});

/** Deliberately unsorted: the UI must order events by t_ms itself. */
export const MOCK_THOUGHT_EVENTS: ThoughtEvent[] = [
  {
    t_ms: 49300,
    agent: "stress",
    kind: "interrupt",
    trigger: "quality_drop_followup",
    internal_reasoning: "The caching claim looks weak; challenge the invalidation story now.",
    target_claim: "cache everything in Redis",
    metrics: { delta_quality: -0.33 },
  },
  {
    t_ms: 6900,
    agent: "technical",
    kind: "route",
    trigger: "turn_end",
    internal_reasoning: "Warm-up answered; route to collision handling in the core round.",
    target_claim: "hash-based short key",
    metrics: { comfort_at_trigger: 0.7 },
  },
  {
    t_ms: 35200,
    agent: "stress",
    kind: "interrupt",
    trigger: "comfort_level_threshold",
    internal_reasoning: "Retry cost was not quantified; interrupt before a hand-wave lands.",
    target_claim: "check the database and retry",
    metrics: { comfort_at_trigger: 0.88 },
  },
  {
    t_ms: 39500,
    agent: "evaluator",
    kind: "quality_drop",
    trigger: "delta_quality_le_-0.25",
    internal_reasoning: "Answer quality fell from 0.62 to 0.29 on the caching claim.",
    target_claim: null,
    metrics: { delta_quality: -0.33 },
  },
  {
    t_ms: 38600,
    agent: "stress",
    kind: "interrupt_deferred",
    trigger: "candidate_mid_sentence",
    internal_reasoning: "Candidate was mid-clause; deferred the interrupt to the next pause.",
    target_claim: null,
    metrics: {},
  },
  {
    t_ms: 19600,
    agent: "technical",
    kind: "probe",
    trigger: "answer_incomplete",
    internal_reasoning: "Collision handling was not addressed; probe for the retry strategy.",
    target_claim: "avoid collisions",
    metrics: { comfort_at_trigger: 0.81 },
  },
  {
    t_ms: 53500,
    agent: "technical",
    kind: "route",
    trigger: "recovery_detected",
    internal_reasoning: "Candidate recovered with TTL and write-through; move to scaling.",
    target_claim: null,
    metrics: { answer_quality: 0.84 },
  },
  {
    t_ms: 66500,
    agent: "hr",
    kind: "phase_change",
    trigger: "phase_transition",
    internal_reasoning: "Core round complete; switch to behavioural questions.",
    target_claim: null,
    metrics: {},
  },
  {
    t_ms: 67000,
    agent: "hr",
    kind: "probe",
    trigger: "behavioral_gap",
    internal_reasoning: "No teamwork example yet; ask for a disagreement with a teammate.",
    target_claim: null,
    metrics: {},
  },
  {
    t_ms: 84600,
    agent: "evaluator",
    kind: "observation",
    trigger: "hedging_detected",
    internal_reasoning: "Candidate hedged twice with filler words; clarity score reduced.",
    target_claim: null,
    metrics: { communication_clarity: 0.55 },
  },
];

export const MOCK_GHOST: GhostResponse = createGhostResponse({
  session_id: "00000000-0000-4000-8000-0000000000a1",
  transcript: MOCK_TURNS,
  thought_events: MOCK_THOUGHT_EVENTS,
  moment_of_loss_t_ms: MOCK_MOMENT_OF_LOSS.t_ms,
});

export const MOCK_SHARED_REPORT: SharedReportResponse = createSharedReportResponse({
  status: "ready",
  candidate_first_name: "Asha",
  company_slug: "acme",
  mode: "focus",
  metrics: MOCK_REPORT.metrics,
  radar: MOCK_RADAR,
  moment_of_loss: MOCK_MOMENT_OF_LOSS,
  narrative: MOCK_REPORT.narrative,
  annotated_transcript: MOCK_TURNS,
});

export const MOCK_SHARE_URL = `https://mockos.example/share/${MOCK_SHARE_TOKEN}`;

export const evaluationHandlers: RequestHandler[] = [
  evaluationGetReportHandler(MOCK_REPORT, { baseURL }),
  evaluationGetGhostHandler(MOCK_GHOST, { baseURL }),
  evaluationCreateShareHandler(
    createShareResponse({ url: MOCK_SHARE_URL, shared_at: "2026-12-01T10:00:00Z" }),
    { baseURL },
  ),
  evaluationRevokeShareHandler(() => new Response(null, { status: 204 }), { baseURL }),
  evaluationGetSharedReportHandler(MOCK_SHARED_REPORT, { baseURL }),
];
