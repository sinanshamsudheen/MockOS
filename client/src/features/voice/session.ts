// Non-React voice session: owns the PipecatClient, connect attempts and the 30 s reconnect window.
import { PipecatClient, type RTVIMessage, type Transport } from "@pipecat-ai/client-js";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";
import type { IceServer } from "@/lib/api";
import { env } from "@/lib/env";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { useNoticeStore, useRoomStore } from "@/stores";
import { FakeTransport } from "./fake/FakeTransport";
import { applyMicConstraints } from "./micConstraints";
import { createReconnectController } from "./reconnect";
import { routeBotOutput, routeServerMessage, routeUserInput } from "./routing";

/** Generated ICE servers → RTCIceServer. Kubb's `null` credentials become `undefined`. */
export function toRtcIceServers(servers: readonly IceServer[]): RTCIceServer[] {
  return servers.map((s) => ({
    urls: s.urls,
    username: s.username ?? undefined,
    credential: s.credential ?? undefined,
  }));
}

export function voiceOfferUrl(sessionId: string): string {
  return `${env.NEXT_PUBLIC_API_BASE_URL}/api/v1/sessions/${encodeURIComponent(sessionId)}/webrtc/offer`;
}

/** Fresh headers per attempt so a reconnect carries the current Supabase token. */
export async function currentAuthHeaders(): Promise<Headers> {
  const headers = new Headers();
  const { data } = await getSupabaseBrowserClient().auth.getSession();
  const token = data.session?.access_token;
  if (token) headers.set("Authorization", `Bearer ${token}`);
  return headers;
}

export function isFakeTransport(): boolean {
  return env.NEXT_PUBLIC_VOICE_TRANSPORT === "fake";
}

function createTransport(iceServers: RTCIceServer[]): Transport {
  return isFakeTransport() ? new FakeTransport() : new SmallWebRTCTransport({ iceServers });
}

export type VoiceSession = {
  client: PipecatClient;
  start: () => void;
  stop: () => void;
};

export function createVoiceSession(sessionId: string, iceServers: RTCIceServer[]): VoiceSession {
  const fake = isFakeTransport();
  let started = false;
  let stopped = false;
  let hasTried = false;
  let quietDisconnects = 0;

  const client: PipecatClient = new PipecatClient({
    transport: createTransport(iceServers),
    enableMic: true,
    enableCam: false,
    callbacks: {
      onServerMessage: (data: unknown) => {
        routeServerMessage(data);
      },
      onUserInput: routeUserInput,
      onBotOutput: routeBotOutput,
      onDisconnected: () => {
        if (started && !stopped && quietDisconnects === 0) reconnect.start();
      },
      onTransportStateChanged: (state) => {
        if (state === "error" && started && !stopped) reconnect.start();
      },
      onError: (message: RTVIMessage) => {
        console.warn("[voice] transport error", message.data);
      },
    },
  });

  /** Our own disconnects (before a retry, or on stop) must not re-enter the reconnect window. */
  const disconnectQuietly = async (): Promise<void> => {
    quietDisconnects += 1;
    try {
      await client.disconnect();
    } catch {
      // Already disconnected; nothing to clean up.
    } finally {
      quietDisconnects -= 1;
    }
  };

  const attempt = async (): Promise<void> => {
    if (hasTried) await disconnectQuietly();
    hasTried = true;
    try {
      await client.initDevices();
    } catch {
      // Device init failures surface through onDeviceError; the connect below still tries.
    }
    const params = fake
      ? undefined
      : {
          webrtcRequestParams: {
            endpoint: voiceOfferUrl(sessionId),
            headers: await currentAuthHeaders(),
          },
        };
    await client.connect(params);
    await applyMicConstraints(client.tracks().local.audio);
  };

  const reconnect = createReconnectController({
    attempt,
    now: () => Date.now(),
    setTimer: (fn, ms) => setTimeout(fn, ms),
    clearTimer: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
    onReconnecting: () => {
      useRoomStore.getState().setConnection("reconnecting");
      useNoticeStore.getState().push({
        type: "session.notice",
        level: "warning",
        code: "reconnecting",
        message: "Connection lost. Reconnecting…",
      });
    },
    onRecovered: () => {
      useRoomStore.getState().setConnection("connected");
      useNoticeStore.getState().clearBanner("reconnecting");
    },
    onGiveUp: () => {
      useRoomStore.getState().setConnection("failed");
      useNoticeStore.getState().push({
        type: "session.notice",
        level: "error",
        code: "reconnecting",
        message: "We could not reconnect. End the interview to generate your report.",
      });
    },
  });

  return {
    client,
    start: () => {
      if (started) return;
      started = true;
      stopped = false;
      useRoomStore.getState().setConnection("connecting");
      attempt().then(
        () => {
          if (!stopped) useRoomStore.getState().setConnection("connected");
        },
        () => {
          if (!stopped) reconnect.start();
        },
      );
    },
    stop: () => {
      if (!started) return;
      stopped = true;
      reconnect.stop();
      void disconnectQuietly().then(() => useRoomStore.getState().setConnection("disconnected"));
    },
  };
}
