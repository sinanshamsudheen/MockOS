import { create } from "zustand";
import type { Speaker } from "./types";

export type CaptionSegment = { id: number; speaker: Speaker; text: string; atMs: number };
export type PartialCaption = { speaker: Speaker; text: string } | null;

export type TranscriptState = {
  segments: CaptionSegment[];
  partial: PartialCaption;
  /** Adds a final segment (clears the partial for that speaker). */
  addFinal: (speaker: Speaker, text: string, atMs?: number) => void;
  /** Replaces the in-progress (interim) caption. */
  setPartial: (partial: PartialCaption) => void;
  reset: () => void;
};

let nextId = 1;

export const useTranscriptStore = create<TranscriptState>()((set) => ({
  segments: [],
  partial: null,
  addFinal: (speaker, text, atMs = Date.now()) =>
    set((s) => {
      const trimmed = text.trim();
      if (!trimmed) return s;
      const last = s.segments.at(-1);
      // Merge consecutive bot sentences from the same speaker into one caption line.
      if (last && last.speaker === speaker && speaker !== "candidate") {
        const merged = { ...last, text: `${last.text} ${trimmed}` };
        return { segments: [...s.segments.slice(0, -1), merged], partial: null };
      }
      return {
        segments: [...s.segments, { id: nextId++, speaker, text: trimmed, atMs }],
        partial: s.partial?.speaker === speaker ? null : s.partial,
      };
    }),
  setPartial: (partial) => set({ partial }),
  reset: () => set({ segments: [], partial: null }),
}));
