// Browser-TTS fallback for `tts.fallback` (docs/FRONTEND.md §7). While it speaks, it owns
// audioStore.botAmplitude; the analyser loop checks isFallbackSpeaking() and stays out.
import { useAudioStore, useRoomStore } from "@/stores";
import type { AgentId } from "@/stores/types";

const ENVELOPE_MS = 40;
let fallbackSpeaking = false;

export function isFallbackSpeaking(): boolean {
  return fallbackSpeaking;
}

/** Fake mouth envelope: a bounded, deterministic wobble while speech is active. */
export function envelopeAt(elapsedMs: number): number {
  return 0.3 + 0.25 * Math.abs(Math.sin((elapsedMs / 1000) * Math.PI * 2 * 3.5));
}

export function speakFallback(agent: AgentId, text: string): void {
  const synth = typeof window === "undefined" ? undefined : window.speechSynthesis;
  const UtteranceCtor = globalThis.SpeechSynthesisUtterance as
    | typeof SpeechSynthesisUtterance
    | undefined;
  if (!synth || !UtteranceCtor) return;

  const utterance = new UtteranceCtor(text);
  const started = Date.now();
  let timer: ReturnType<typeof setInterval> | undefined;

  const finish = () => {
    if (timer !== undefined) clearInterval(timer);
    timer = undefined;
    fallbackSpeaking = false;
    useAudioStore.getState().setBotAmplitude(0);
    const pose = useRoomStore.getState().agents[agent].pose;
    useRoomStore.getState().setAgentState(agent, pose, false);
  };

  utterance.onstart = () => {
    fallbackSpeaking = true;
    const pose = useRoomStore.getState().agents[agent].pose;
    useRoomStore.getState().setAgentState(agent, pose, true);
    timer = setInterval(() => {
      useAudioStore.getState().setBotAmplitude(envelopeAt(Date.now() - started));
    }, ENVELOPE_MS);
  };
  utterance.onend = finish;
  utterance.onerror = finish;
  synth.speak(utterance);
}
