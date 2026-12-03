// RTVI → store routing (docs/API.md §3, docs/FRONTEND.md §2). Pure apart from store writes;
// `now` and side-effect sinks are injectable so tests need no DOM.
import { toast } from "sonner";
import type { SessionNoticeMessage } from "@/lib/api";
import {
  useEditorStore,
  useMetricsStore,
  useNoticeStore,
  useRoomStore,
  useTranscriptStore,
} from "@/stores";
import type { AgentId } from "@/stores/types";
import { parseServerMessage } from "./protocol";
import { speakFallback } from "./ttsFallback";

export type RouteDeps = {
  now: () => number;
  speakFallback: (agent: AgentId, text: string) => void;
  notify: (notice: SessionNoticeMessage) => void;
};

export const defaultRouteDeps: RouteDeps = {
  now: () => Date.now(),
  speakFallback,
  notify: (notice) => {
    const show =
      notice.level === "error"
        ? toast.error
        : notice.level === "warning"
          ? toast.warning
          : toast.info;
    show(notice.message);
  },
};

export type RouteResult = { handled: true; type: string } | { handled: false };

/** Routes one untrusted RTVI server-message payload. Unknown or invalid payloads are ignored. */
export function routeServerMessage(raw: unknown, deps: RouteDeps = defaultRouteDeps): RouteResult {
  const msg = parseServerMessage(raw);
  if (!msg) return { handled: false };
  const room = useRoomStore.getState();
  switch (msg.type) {
    case "agent.state":
      room.setAgentState(msg.agent, msg.pose, msg.speaking);
      break;
    case "phase.change":
      // Both timestamps are session-relative, so their difference is the remaining time.
      room.setPhase(msg.phase, deps.now() + (msg.ends_at_ms - msg.ts_ms));
      break;
    case "metrics.update":
      useMetricsStore.getState().push({
        confidence: msg.confidence,
        clarity: msg.clarity,
        technicalAccuracy: msg.technical_accuracy,
        tsMs: msg.ts_ms,
      });
      break;
    case "code.open":
      useEditorStore.getState().openProblem(msg.problem_id);
      break;
    case "code.result":
      useEditorStore.getState().setResult(msg);
      break;
    case "session.notice":
      useNoticeStore.getState().push(msg);
      deps.notify(msg);
      break;
    case "session.ending":
      room.setEnding({ reason: msg.reason, at: deps.now() + msg.in_ms });
      break;
    case "tts.fallback":
      deps.speakFallback(msg.agent, msg.text);
      break;
  }
  return { handled: true, type: msg.type };
}

/** Candidate transcription (RTVI `user-input`). Interim results go to the partial caption. */
export function routeUserInput(data: { text: string; input_type: string; final: boolean }): void {
  const transcript = useTranscriptStore.getState();
  if (data.input_type === "backchannel") return;
  if (data.input_type === "chat" || data.final) {
    transcript.addFinal("candidate", data.text);
    return;
  }
  transcript.setPartial({ speaker: "candidate", text: data.text });
}

/** Agent sentence (RTVI `bot-output`). Only whole sentences become captions. */
export function routeBotOutput(data: { text: string; output_type?: string }): void {
  if (data.output_type !== "sentence") return;
  const speaker = useRoomStore.getState().activeAgent ?? "technical";
  useTranscriptStore.getState().addFinal(speaker, data.text);
}
