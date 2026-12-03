// Looping bot "voice" for the fake transport: a tone through a gain envelope into a
// MediaStreamDestination. The real AnalyserNode path (useBotAmplitude) runs on this track.
// Feature-detected: returns undefined where Web Audio is unavailable (jsdom).

export type BotAudioSource = {
  track: MediaStreamTrack;
  setSpeaking: (on: boolean) => void;
  /** Resumes a suspended context (browsers require a user gesture). */
  resume: () => void;
  dispose: () => void;
};

type AudioCtor = new () => AudioContext;

export function createBotAudioSource(): BotAudioSource | undefined {
  const scope = globalThis as typeof globalThis & { webkitAudioContext?: AudioCtor };
  const Ctor = (scope.AudioContext as AudioCtor | undefined) ?? scope.webkitAudioContext;
  if (!Ctor || typeof MediaStreamAudioDestinationNode === "undefined") return undefined;

  const ctx = new Ctor();
  const osc = ctx.createOscillator();
  osc.type = "triangle";
  osc.frequency.value = 170;
  const gain = ctx.createGain();
  gain.gain.value = 0;
  const destination = ctx.createMediaStreamDestination();
  osc.connect(gain).connect(destination);
  osc.start();

  const track = destination.stream.getAudioTracks()[0];
  if (!track) {
    void ctx.close();
    return undefined;
  }

  return {
    track,
    setSpeaking: (on) => {
      const now = ctx.currentTime;
      gain.gain.cancelScheduledValues(now);
      gain.gain.setTargetAtTime(on ? 0.35 : 0, now, 0.02);
    },
    resume: () => {
      if (ctx.state === "suspended") void ctx.resume();
    },
    dispose: () => {
      osc.stop();
      track.stop();
      void ctx.close();
    },
  };
}
