"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { useAudioStore } from "@/stores";
import { amplitudeFromSamples, smoothAmplitude } from "./amplitude";

export type MicCheckProps = {
  /** Called when the candidate continues; the mic preview is released first. */
  onContinue: () => void;
};

type MicStatus = "idle" | "requesting" | "ready" | "denied" | "unavailable";

const MIC_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

/** Live level meter on a microphone stream. Returns the cleanup that stops everything. */
function startMeter(stream: MediaStream): () => void {
  const Ctor = globalThis.AudioContext;
  const ctx = Ctor ? new Ctor() : undefined;
  const analyser = ctx?.createAnalyser();
  const source = ctx && analyser ? ctx.createMediaStreamSource(stream) : undefined;
  source?.connect(analyser as AnalyserNode);
  const samples = new Float32Array(analyser?.fftSize ?? 1024);
  let level = 0;
  let last = performance.now();
  let frame = 0;
  const tick = (now: number) => {
    if (analyser) {
      analyser.getFloatTimeDomainData(samples);
      level = smoothAmplitude(level, amplitudeFromSamples(samples), now - last);
      useAudioStore.getState().setMicLevel(level);
    }
    last = now;
    frame = requestAnimationFrame(tick);
  };
  frame = requestAnimationFrame(tick);
  return () => {
    cancelAnimationFrame(frame);
    source?.disconnect();
    void ctx?.close();
    for (const track of stream.getTracks()) track.stop();
    useAudioStore.getState().setMicLevel(0);
  };
}

/** Pre-interview microphone check: permission, live level, headphones advice (FR-VOICE-1). */
export function MicCheck({ onContinue }: MicCheckProps) {
  const [status, setStatus] = useState<MicStatus>("idle");
  const meterRef = useRef<HTMLDivElement>(null);
  const releaseRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    // The meter bar is written through a ref on every level change, not through React state.
    const unsubscribe = useAudioStore.subscribe((s) => {
      if (meterRef.current) meterRef.current.style.transform = `scaleX(${s.micLevel})`;
    });
    return () => {
      unsubscribe();
      releaseRef.current?.();
      releaseRef.current = null;
    };
  }, []);

  async function requestMicrophone() {
    if (!navigator.mediaDevices?.getUserMedia) {
      setStatus("unavailable");
      return;
    }
    setStatus("requesting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS });
      releaseRef.current?.();
      releaseRef.current = startMeter(stream);
      setStatus("ready");
    } catch (error) {
      const name = error instanceof DOMException ? error.name : "";
      setStatus(name === "NotAllowedError" || name === "SecurityError" ? "denied" : "unavailable");
    }
  }

  function continueInterview() {
    releaseRef.current?.();
    releaseRef.current = null;
    onContinue();
  }

  return (
    <section aria-labelledby="mic-check-heading" className="flex flex-col gap-md">
      <h2 id="mic-check-heading" className="text-body-lg font-semibold text-ink">
        Check your microphone
      </h2>
      <p className="text-body-sm text-ink-muted">
        Use headphones so the panel does not hear itself, and speak a sentence to test the level.
      </p>

      {status === "idle" || status === "requesting" ? (
        <Button type="button" onClick={requestMicrophone} disabled={status === "requesting"}>
          Allow microphone
        </Button>
      ) : null}

      {status === "ready" ? (
        <div className="flex flex-col gap-xs">
          <p className="text-body-sm text-success">Microphone working.</p>
          <div className="h-2 w-full overflow-hidden rounded-pill bg-surface-2">
            <div
              ref={meterRef}
              data-testid="mic-meter"
              aria-hidden="true"
              className="h-full origin-left bg-success"
              style={{ transform: "scaleX(0)" }}
            />
          </div>
        </div>
      ) : null}

      {status === "denied" ? (
        <p role="alert" className="text-body-sm text-danger">
          Microphone access was blocked. Allow it in your browser settings and reload this page.
        </p>
      ) : null}

      {status === "unavailable" ? (
        <p role="alert" className="text-body-sm text-warning">
          No usable microphone was found. You can continue, but the panel will not hear you.
        </p>
      ) : null}

      <Button type="button" onClick={continueInterview} disabled={status === "requesting"}>
        Continue
      </Button>
    </section>
  );
}
