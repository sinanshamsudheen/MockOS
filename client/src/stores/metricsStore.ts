import { create } from "zustand";

export type MetricsSnapshot = {
  confidence: number;
  clarity: number;
  technicalAccuracy: number;
  tsMs: number;
};

export type MetricsState = {
  confidence: number | null;
  clarity: number | null;
  technicalAccuracy: number | null;
  history: MetricsSnapshot[];
  push: (snapshot: MetricsSnapshot) => void;
  reset: () => void;
};

export const useMetricsStore = create<MetricsState>()((set) => ({
  confidence: null,
  clarity: null,
  technicalAccuracy: null,
  history: [],
  push: (snapshot) =>
    set((s) => ({
      confidence: snapshot.confidence,
      clarity: snapshot.clarity,
      technicalAccuracy: snapshot.technicalAccuracy,
      history: [...s.history, snapshot],
    })),
  reset: () => set({ confidence: null, clarity: null, technicalAccuracy: null, history: [] }),
}));
