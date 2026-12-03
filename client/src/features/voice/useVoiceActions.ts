"use client";

import { usePipecatClient, usePipecatClientMicControl } from "@pipecat-ai/client-react";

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
    requestRepeat: () => client?.sendClientMessage("candidate.request_repeat", {}),
    endSession: () => client?.sendClientMessage("candidate.end_session", {}),
  };
}
