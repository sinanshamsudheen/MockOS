import type { LucideIcon } from "lucide-react";
import { CircleAlertIcon, CircleCheckIcon, CircleIcon, CircleXIcon } from "lucide-react";
import type {
  AnswerColorKey,
  InterviewModeKey,
  RadarAxisAxisEnumKey,
  SpeakerKey,
  ThoughtAgentKey,
  ThoughtEventKindEnumKey,
} from "@/lib/api";

/** Agent lanes in display order: three spoken agents, then the evaluator (FR-GHOST-1). */
export const AGENT_ORDER: readonly ThoughtAgentKey[] = ["technical", "hr", "stress", "evaluator"];

export function isThoughtAgent(value: string): value is ThoughtAgentKey {
  return (AGENT_ORDER as readonly string[]).includes(value);
}

type AnswerTone = {
  label: string;
  text: string;
  border: string;
  Icon: LucideIcon;
};

/** Colour is never the only signal: every tone carries an icon and a text label (docs/FRONTEND.md §10). */
export const ANSWER_TONE: Record<AnswerColorKey, AnswerTone> = {
  green: {
    label: "Strong answer",
    text: "text-success",
    border: "border-l-success",
    Icon: CircleCheckIcon,
  },
  yellow: {
    label: "Partial answer",
    text: "text-warning",
    border: "border-l-warning",
    Icon: CircleAlertIcon,
  },
  red: { label: "Weak answer", text: "text-danger", border: "border-l-danger", Icon: CircleXIcon },
};

export const NOT_SCORED_TONE = {
  label: "Not scored",
  text: "text-ink-subtle",
  border: "border-l-hairline-strong",
  Icon: CircleIcon,
} as const satisfies AnswerTone;

export const AGENT_TONE: Record<ThoughtAgentKey, { label: string; text: string; border: string }> =
  {
    technical: {
      label: "Technical lead",
      text: "text-agent-technical",
      border: "border-l-agent-technical",
    },
    hr: { label: "HR manager", text: "text-agent-hr", border: "border-l-agent-hr" },
    stress: { label: "Stress tester", text: "text-agent-stress", border: "border-l-agent-stress" },
    evaluator: {
      label: "Evaluator",
      text: "text-agent-evaluator",
      border: "border-l-agent-evaluator",
    },
  };

export const SPEAKER_LABEL: Record<SpeakerKey, string> = {
  candidate: "Candidate",
  technical: "Technical lead",
  hr: "HR manager",
  stress: "Stress tester",
};

export const KIND_LABEL: Record<ThoughtEventKindEnumKey, string> = {
  route: "Route",
  interrupt: "Interrupt",
  interrupt_deferred: "Deferred interrupt",
  pivot: "Pivot",
  probe: "Probe",
  code_followup: "Code follow-up",
  quality_drop: "Quality drop",
  phase_change: "Phase change",
  observation: "Observation",
};

export const AXIS_LABEL: Record<RadarAxisAxisEnumKey, string> = {
  technical_depth: "Technical depth",
  problem_decomposition: "Problem decomposition",
  communication_clarity: "Communication clarity",
  pressure_handling: "Pressure handling",
  cultural_fit: "Cultural fit",
  structured_thinking: "Structured thinking",
};

export const MODE_LABEL: Record<InterviewModeKey, string> = {
  full_panel: "Full panel",
  focus: "Focus",
  company: "Company",
  branch: "Branch",
  blitz: "Blitz",
};

export function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

/** Formats a 0–1 score as a whole percentage, e.g. 0.714 -> "71%". */
export function formatPercent(value: number): string {
  return `${Math.round(clamp01(value) * 100)}%`;
}

/** Session-relative milliseconds as m:ss, e.g. 39500 -> "0:39". */
export function formatMs(ms: number): string {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

/** "comfort_level_threshold" -> "comfort level threshold". */
export function humanize(snake: string): string {
  return snake.replace(/_/g, " ");
}

export function formatMetric(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(2);
}
