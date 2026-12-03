import { z } from "zod";
import type { ServerMessage } from "@/lib/api";

// Hand-written runtime validator for the RTVI server messages (docs/API.md §3). The generated
// types are the source of truth; the assignability checks below fail `tsc` on any drift.
const agentId = z.enum(["technical", "hr", "stress"]);
const pose = z.enum([
  "idle",
  "thinking",
  "skeptical",
  "impressed",
  "aggressive",
  "engaged",
  "concerned",
]);
const phase = z.enum([
  "intro",
  "aptitude",
  "dsa",
  "coding",
  "system_design",
  "core",
  "hr",
  "closing",
]);
const noticeCode = z.enum([
  "stt_unavailable",
  "stt_reconnecting",
  "tts_fallback",
  "llm_unavailable",
  "db_degraded",
  "code_exec_slow",
  "reconnecting",
]);

export const serverMessageSchema = z.discriminatedUnion("type", [
  z.object({
    type: z.literal("agent.state"),
    agent: agentId,
    pose,
    speaking: z.boolean(),
    ts_ms: z.number(),
  }),
  z.object({
    type: z.literal("phase.change"),
    phase,
    ends_at_ms: z.number(),
    ts_ms: z.number(),
  }),
  z.object({
    type: z.literal("metrics.update"),
    confidence: z.number(),
    clarity: z.number(),
    technical_accuracy: z.number(),
    ts_ms: z.number(),
  }),
  z.object({
    type: z.literal("code.open"),
    problem_id: z.string(),
    ts_ms: z.number(),
  }),
  z.object({
    type: z.literal("code.result"),
    submission_id: z.string(),
    kind: z.enum(["run", "submit"]),
    passed: z.number(),
    total: z.number(),
    failing: z.array(z.string()),
    status: z.enum(["ok", "compile_error", "runtime_error", "timeout", "execution_failed"]),
    ts_ms: z.number(),
  }),
  z.object({
    type: z.literal("session.notice"),
    level: z.enum(["info", "warning", "error"]),
    code: noticeCode,
    message: z.string(),
  }),
  z.object({
    type: z.literal("tts.fallback"),
    agent: agentId,
    text: z.string(),
  }),
  z.object({
    type: z.literal("session.ending"),
    reason: z.enum(["time_limit", "user", "error"]),
    in_ms: z.number(),
  }),
]);

export type ParsedServerMessage = z.infer<typeof serverMessageSchema>;

// Drift guard: both directions must hold so a field added to either side breaks the build.
const _parsedIsGenerated: ServerMessage = {} as ParsedServerMessage;
const _generatedIsParsed: ParsedServerMessage = {} as ServerMessage;
void _parsedIsGenerated;
void _generatedIsParsed;

/** Parses an untrusted RTVI payload; returns undefined for anything malformed or unknown. */
export function parseServerMessage(raw: unknown): ParsedServerMessage | undefined {
  const result = serverMessageSchema.safeParse(raw);
  return result.success ? result.data : undefined;
}
