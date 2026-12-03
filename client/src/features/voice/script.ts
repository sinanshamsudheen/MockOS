// Scripted interview used by the fake transport (NEXT_PUBLIC_VOICE_TRANSPORT=fake).
// Times are milliseconds after the bot is ready; they are divided by the playback speed.
import type { ServerMessage } from "@/lib/api";

export type ScriptEntry =
  | { at: number; kind: "server"; message: ServerMessage }
  | { at: number; kind: "bot-speaking"; on: boolean }
  | { at: number; kind: "bot-text"; text: string }
  | { at: number; kind: "candidate-text"; text: string };

/** Caption texts, exported so Playwright and tests can assert on them. */
export const CAPTIONS = {
  techIntro:
    "Welcome to the boardroom. I'm the technical lead, and we'll start with a DSA question.",
  candidateClarify: "Thanks, happy to start. Could I clarify the input constraints first?",
  techAnswer: "Good question. The array has up to one hundred thousand values, so aim for n log n.",
  stressPush: "Two of the three samples pass. Explain why the third one fails.",
  hrQuestion: "Tell me about a time you disagreed with a teammate and how it was resolved.",
  candidateHr: "I once pushed back on a deadline, and we agreed on a smaller scope.",
  stressVague: "That answer was vague. Be specific about your own decision.",
} as const;

const PROBLEM_ID = "two-sum-variant";

export const FAKE_SCRIPT: readonly ScriptEntry[] = [
  {
    at: 0,
    kind: "server",
    message: { type: "phase.change", phase: "intro", ends_at_ms: 300_000, ts_ms: 0 },
  },
  {
    at: 300,
    kind: "server",
    message: {
      type: "agent.state",
      agent: "technical",
      pose: "thinking",
      speaking: false,
      ts_ms: 300,
    },
  },
  {
    at: 600,
    kind: "server",
    message: { type: "agent.state", agent: "technical", pose: "idle", speaking: true, ts_ms: 600 },
  },
  { at: 600, kind: "bot-speaking", on: true },
  { at: 600, kind: "bot-text", text: CAPTIONS.techIntro },
  { at: 4_200, kind: "bot-speaking", on: false },
  {
    at: 4_200,
    kind: "server",
    message: {
      type: "agent.state",
      agent: "technical",
      pose: "thinking",
      speaking: false,
      ts_ms: 4_200,
    },
  },
  {
    at: 2_500,
    kind: "server",
    message: { type: "phase.change", phase: "dsa", ends_at_ms: 300_000, ts_ms: 2_500 },
  },
  { at: 4_500, kind: "candidate-text", text: CAPTIONS.candidateClarify },
  {
    at: 7_000,
    kind: "server",
    message: {
      type: "agent.state",
      agent: "technical",
      pose: "impressed",
      speaking: true,
      ts_ms: 7_000,
    },
  },
  { at: 7_000, kind: "bot-speaking", on: true },
  { at: 7_000, kind: "bot-text", text: CAPTIONS.techAnswer },
  { at: 9_800, kind: "bot-speaking", on: false },
  {
    at: 9_800,
    kind: "server",
    message: {
      type: "agent.state",
      agent: "technical",
      pose: "thinking",
      speaking: false,
      ts_ms: 9_800,
    },
  },
  {
    at: 10_000,
    kind: "server",
    message: { type: "phase.change", phase: "coding", ends_at_ms: 900_000, ts_ms: 10_000 },
  },
  {
    at: 10_100,
    kind: "server",
    message: { type: "code.open", problem_id: PROBLEM_ID, ts_ms: 10_100 },
  },
  {
    at: 12_000,
    kind: "server",
    message: {
      type: "metrics.update",
      confidence: 0.62,
      clarity: 0.7,
      technical_accuracy: 0.55,
      ts_ms: 12_000,
    },
  },
  {
    at: 14_000,
    kind: "server",
    message: {
      type: "code.result",
      submission_id: "sub-fake-1",
      kind: "run",
      passed: 2,
      total: 3,
      failing: ["empty array"],
      status: "ok",
      ts_ms: 14_000,
    },
  },
  {
    at: 15_000,
    kind: "server",
    message: {
      type: "agent.state",
      agent: "stress",
      pose: "aggressive",
      speaking: true,
      ts_ms: 15_000,
    },
  },
  { at: 15_000, kind: "bot-speaking", on: true },
  { at: 15_000, kind: "bot-text", text: CAPTIONS.stressPush },
  { at: 18_000, kind: "bot-speaking", on: false },
  {
    at: 18_000,
    kind: "server",
    message: {
      type: "agent.state",
      agent: "stress",
      pose: "skeptical",
      speaking: false,
      ts_ms: 18_000,
    },
  },
  {
    at: 18_500,
    kind: "server",
    message: {
      type: "session.notice",
      level: "info",
      code: "code_exec_slow",
      message: "Code execution is taking longer than usual.",
    },
  },
  {
    at: 20_000,
    kind: "server",
    message: { type: "phase.change", phase: "hr", ends_at_ms: 900_000, ts_ms: 20_000 },
  },
  {
    at: 20_000,
    kind: "server",
    message: { type: "agent.state", agent: "hr", pose: "engaged", speaking: true, ts_ms: 20_000 },
  },
  { at: 20_000, kind: "bot-speaking", on: true },
  { at: 20_000, kind: "bot-text", text: CAPTIONS.hrQuestion },
  { at: 24_000, kind: "bot-speaking", on: false },
  {
    at: 24_000,
    kind: "server",
    message: { type: "agent.state", agent: "hr", pose: "engaged", speaking: false, ts_ms: 24_000 },
  },
  { at: 24_500, kind: "candidate-text", text: CAPTIONS.candidateHr },
  {
    at: 26_000,
    kind: "server",
    message: {
      type: "metrics.update",
      confidence: 0.7,
      clarity: 0.74,
      technical_accuracy: 0.6,
      ts_ms: 26_000,
    },
  },
  {
    at: 27_000,
    kind: "server",
    message: {
      type: "agent.state",
      agent: "stress",
      pose: "aggressive",
      speaking: true,
      ts_ms: 27_000,
    },
  },
  { at: 27_000, kind: "bot-speaking", on: true },
  { at: 27_000, kind: "bot-text", text: CAPTIONS.stressVague },
  { at: 30_000, kind: "bot-speaking", on: false },
  {
    at: 30_000,
    kind: "server",
    message: {
      type: "agent.state",
      agent: "stress",
      pose: "skeptical",
      speaking: false,
      ts_ms: 30_000,
    },
  },
];

export type PlannedEntry = { delayMs: number; entry: ScriptEntry };

/** Sorts the script into concrete delays for a playback speed. Stable for equal times. */
export function planScript(script: readonly ScriptEntry[], speed: number): PlannedEntry[] {
  const factor = speed > 0 ? speed : 1;
  return script
    .map((entry, index) => ({ delayMs: entry.at / factor, entry, index }))
    .sort((a, b) => a.delayMs - b.delayMs || a.index - b.index)
    .map(({ delayMs, entry }) => ({ delayMs, entry }));
}
