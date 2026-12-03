"use client";

import type { PipecatClient } from "@pipecat-ai/client-js";
import { usePipecatClient, usePipecatClientMicControl } from "@pipecat-ai/client-react";
import type { ClientMessage } from "@/lib/api";

export type VoiceActions = {
  isMicEnabled: boolean;
  setMicEnabled: (enabled: boolean) => void;
  /** "Could you repeat that?" (candidate.request_repeat). */
  requestRepeat: () => void;
  /** Tells the server the candidate is ending (candidate.end_session). */
  endSession: () => void;
};

/** Candidate-side controls for the room. Must render inside VoiceProvider. */
export function useVoiceActions(): VoiceActions {
  const client = usePipecatClient();
  const mic = usePipecatClientMicControl();
  return {
    isMicEnabled: mic.isMicEnabled,
    setMicEnabled: mic.enableMic,
    requestRepeat: () => sendBestEffort(client, "candidate.request_repeat"),
    endSession: () => sendBestEffort(client, "candidate.end_session"),
  };
}

/**
 * RTVI client messages are a courtesy signal: sendClientMessage throws when the transport is not
 * ready (connecting, reconnecting, closed). Never let that block the REST call that follows
 * (e.g. POST /sessions/{id}/end), so swallow and report instead.
 */
export function sendBestEffort(
  client: Pick<PipecatClient, "sendClientMessage"> | undefined,
  type: ClientMessage["type"],
  data: Record<string, unknown> = {},
): boolean {
  try {
    client?.sendClientMessage(type, data);
    return client !== undefined;
  } catch (err) {
    console.warn(`[voice] could not send ${type}`, err);
    return false;
  }
}
