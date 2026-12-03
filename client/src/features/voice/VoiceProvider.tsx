"use client";

import type { PipecatClient } from "@pipecat-ai/client-js";
import {
  PipecatClientAudio,
  PipecatClientProvider,
  usePipecatClientMediaTrack,
} from "@pipecat-ai/client-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { IceServer } from "@/lib/api";
import { useEditorStore, useRoomStore } from "@/stores";
import { createVoiceSession, toRtcIceServers } from "./session";
import { useBotAmplitude } from "./useBotAmplitude";
import { sendBestEffort } from "./useVoiceActions";

export type VoiceProviderProps = {
  sessionId: string;
  /** ICE servers from POST /sessions (or resume); [] when unknown. */
  iceServers: readonly IceServer[];
  /** False until the scene has loaded; the intro starts only after client.ready. */
  sceneReady?: boolean;
  children: ReactNode;
};

/**
 * Owns the Pipecat connection for one interview room. The connect is deferred one tick so a
 * StrictMode double-mount cancels the first attempt instead of posting two offers.
 */
export function VoiceProvider({
  sessionId,
  iceServers,
  sceneReady = true,
  children,
}: VoiceProviderProps) {
  const [session] = useState(() => createVoiceSession(sessionId, toRtcIceServers(iceServers)));

  useEffect(() => {
    const timer = setTimeout(() => session.start(), 0);
    return () => {
      clearTimeout(timer);
      session.stop();
    };
  }, [session]);

  return (
    <PipecatClientProvider client={session.client}>
      <VoiceEffects client={session.client} ready={sceneReady} />
      <BotAudio />
      {children}
    </PipecatClientProvider>
  );
}

function VoiceEffects({ client, ready }: { client: PipecatClient; ready: boolean }) {
  const connection = useRoomStore((s) => s.connection);
  const sentReady = useRef(false);

  useEffect(() => {
    if (connection !== "connected" || !ready || sentReady.current) return;
    sentReady.current = true;
    sendBestEffort(client, "client.ready");
  }, [connection, ready, client]);

  useEffect(
    () =>
      useEditorStore.subscribe((state, prev) => {
        if (state.focused === prev.focused) return;
        if (useRoomStore.getState().connection !== "connected") return;
        sendBestEffort(client, "editor.focus", { focused: state.focused });
      }),
    [client],
  );

  return null;
}

function BotAudio() {
  const track = usePipecatClientMediaTrack("audio", "bot");
  useBotAmplitude(track);
  return <PipecatClientAudio />;
}
