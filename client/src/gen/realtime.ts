/* Generated from server/schemas/realtime.json by json-schema-to-typescript. DO NOT EDIT. */

/**
 * RTVI server-message `data` payloads (ServerMessage) and client-message payloads (ClientMessage: RTVI `t` = `type`, `d` = remaining fields).
 */
export type MockOSRealtime = ServerMessage | ClientMessage;
export type ServerMessage =
  | AgentStateMessage
  | PhaseChangeMessage
  | MetricsUpdateMessage
  | CodeOpenMessage
  | CodeResultMessage
  | SessionNoticeMessage
  | TtsFallbackMessage
  | SessionEndingMessage;
/**
 * Speaking agents. The Silent Evaluator is not a speaker (see ``ThoughtAgent``).
 */
export type AgentId = "technical" | "hr" | "stress";
export type Pose = "idle" | "thinking" | "skeptical" | "impressed" | "aggressive" | "engaged" | "concerned";
export type Speaking = boolean;
export type TsMs = number;
export type Type = "agent.state";
export type EndsAtMs = number;
export type Phase = "intro" | "aptitude" | "dsa" | "coding" | "system_design" | "core" | "hr" | "closing";
export type TsMs1 = number;
export type Type1 = "phase.change";
export type Clarity = number;
export type Confidence = number;
export type TechnicalAccuracy = number;
export type TsMs2 = number;
export type Type2 = "metrics.update";
export type ProblemId = string;
export type TsMs3 = number;
export type Type3 = "code.open";
export type Failing = string[];
export type SubmissionKind = "run" | "submit";
export type Passed = number;
export type Status = "ok" | "compile_error" | "runtime_error" | "timeout" | "execution_failed";
export type SubmissionId = string;
export type Total = number;
export type TsMs4 = number;
export type Type4 = "code.result";
export type Code =
  | "stt_unavailable"
  | "stt_reconnecting"
  | "tts_fallback"
  | "llm_unavailable"
  | "db_degraded"
  | "code_exec_slow"
  | "reconnecting";
export type Level = "info" | "warning" | "error";
export type Message = string;
export type Type5 = "session.notice";
export type Text = string;
export type Type6 = "tts.fallback";
export type InMs = number;
export type EndReason = "time_limit" | "user" | "error";
export type Type7 = "session.ending";
export type ClientMessage = ClientReadyMessage | EditorFocusMessage | RequestRepeatMessage | EndSessionMessage;
export type Type8 = "client.ready";
export type Focused = boolean;
export type Type9 = "editor.focus";
export type Type10 = "candidate.request_repeat";
export type Type11 = "candidate.end_session";

export interface AgentStateMessage {
  agent: AgentId;
  pose: Pose;
  speaking: Speaking;
  ts_ms: TsMs;
  type: Type;
}
export interface PhaseChangeMessage {
  ends_at_ms: EndsAtMs;
  phase: Phase;
  ts_ms: TsMs1;
  type: Type1;
}
export interface MetricsUpdateMessage {
  clarity: Clarity;
  confidence: Confidence;
  technical_accuracy: TechnicalAccuracy;
  ts_ms: TsMs2;
  type: Type2;
}
export interface CodeOpenMessage {
  problem_id: ProblemId;
  ts_ms: TsMs3;
  type: Type3;
}
export interface CodeResultMessage {
  failing: Failing;
  kind: SubmissionKind;
  passed: Passed;
  status: Status;
  submission_id: SubmissionId;
  total: Total;
  ts_ms: TsMs4;
  type: Type4;
}
export interface SessionNoticeMessage {
  code: Code;
  level: Level;
  message: Message;
  type: Type5;
}
export interface TtsFallbackMessage {
  agent: AgentId;
  text: Text;
  type: Type6;
}
export interface SessionEndingMessage {
  in_ms: InMs;
  reason: EndReason;
  type: Type7;
}
/**
 * Scene + audio ready; server starts the intro.
 */
export interface ClientReadyMessage {
  type: Type8;
}
/**
 * Suppresses stress interrupts while typing.
 */
export interface EditorFocusMessage {
  focused: Focused;
  type: Type9;
}
export interface RequestRepeatMessage {
  type: Type10;
}
export interface EndSessionMessage {
  type: Type11;
}
