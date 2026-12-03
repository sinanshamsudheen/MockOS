"use client";

import { useEffect } from "react";
import { useAudioStore } from "@/stores";
import { amplitudeFromSamples, smoothAmplitude } from "./amplitude";
import { isFallbackSpeaking } from "./ttsFallback";

/**
 * Drives audioStore.botAmplitude from the received bot track: an AnalyserNode, RMS per animation
 * frame, attack/release smoothing. Writes the transient store only, never React state.
 */
export function useBotAmplitude(track: MediaStreamTrack | null): void {
  useEffect(() => {
    if (!track) {
      useAudioStore.getState().setBotAmplitude(0);
      return;
    }
    const scope = globalThis as typeof globalThis & { webkitAudioContext?: typeof AudioContext };
    const Ctor = scope.AudioContext ?? scope.webkitAudioContext;
    if (!Ctor || typeof requestAnimationFrame === "undefined") return;

    const ctx = new Ctor();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    const source = ctx.createMediaStreamSource(new MediaStream([track]));
    source.connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    const resume = () => {
      if (ctx.state === "suspended") void ctx.resume();
    };
    resume();
    window.addEventListener("pointerdown", resume);

    let amplitude = 0;
    let last = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      if (isFallbackSpeaking()) {
        // tts.fallback owns the envelope while it speaks (FRONTEND.md §7).
        amplitude = 0;
      } else {
        analyser.getFloatTimeDomainData(samples);
        amplitude = smoothAmplitude(amplitude, amplitudeFromSamples(samples), now - last);
        useAudioStore.getState().setBotAmplitude(amplitude);
      }
      last = now;
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);

    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointerdown", resume);
      source.disconnect();
      void ctx.close();
      useAudioStore.getState().setBotAmplitude(0);
    };
  }, [track]);
}
