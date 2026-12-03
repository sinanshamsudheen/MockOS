import { create } from "zustand";
import type { CodeResultMessage } from "@/lib/api";

/** Key for one language's draft of one problem (drafts survive closing the panel). */
export const sourceKey = (problemId: string, language: string): string =>
  `${problemId}:${language}`;

export type EditorState = {
  open: boolean;
  problemId: string | null;
  language: string | null;
  source: string;
  lastResult: CodeResultMessage | null;
  focused: boolean;
  /** Per-problem, per-language drafts keyed by `sourceKey(problemId, language)`. */
  sources: Record<string, string>;
  openProblem: (problemId: string) => void;
  close: () => void;
  setLanguage: (language: string) => void;
  setSource: (source: string) => void;
  /** Writes one language's draft; mirrors into `source` when that language is active. */
  setLanguageSource: (problemId: string, language: string, source: string) => void;
  setResult: (result: CodeResultMessage) => void;
  setFocused: (focused: boolean) => void;
  reset: () => void;
};

const initial = {
  open: false,
  problemId: null,
  language: null,
  source: "",
  lastResult: null,
  focused: false,
  sources: {} as Record<string, string>,
};

export const useEditorStore = create<EditorState>()((set) => ({
  ...initial,
  openProblem: (problemId) => set({ open: true, problemId }),
  close: () => set({ open: false }),
  setLanguage: (language) => set({ language }),
  setSource: (source) => set({ source }),
  setLanguageSource: (problemId, language, source) =>
    set((state) => ({
      sources: { ...state.sources, [sourceKey(problemId, language)]: source },
      ...(state.language === language ? { source } : {}),
    })),
  setResult: (lastResult) => set({ lastResult }),
  setFocused: (focused) => set({ focused }),
  reset: () => set(initial),
}));
