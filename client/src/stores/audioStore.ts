import { create } from "zustand";

// Transient per-frame store (docs/FRONTEND.md §2): written by the AnalyserNode loop and read
// with useAudioStore.getState() inside useFrame — never subscribed to via React state.
export type AudioState = {
  /** Smoothed RMS of the received bot audio track, 0–1. */
  botAmplitude: number;
  /** Candidate mic level 0–1 (mic check meter). */
  micLevel: number;
  setBotAmplitude: (value: number) => void;
  setMicLevel: (value: number) => void;
};

export const useAudioStore = create<AudioState>()((set) => ({
  botAmplitude: 0,
  micLevel: 0,
  setBotAmplitude: (botAmplitude) => set({ botAmplitude }),
  setMicLevel: (micLevel) => set({ micLevel }),
}));
