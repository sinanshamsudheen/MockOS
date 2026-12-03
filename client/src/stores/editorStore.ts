import { create } from "zustand";
import type { CodeResultMessage } from "@/lib/api";

export type EditorState = {
  open: boolean;
  problemId: string | null;
  language: string | null;
  source: string;
  lastResult: CodeResultMessage | null;
  focused: boolean;
  openProblem: (problemId: string) => void;
  close: () => void;
  setLanguage: (language: string) => void;
  setSource: (source: string) => void;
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
};

export const useEditorStore = create<EditorState>()((set) => ({
  ...initial,
  openProblem: (problemId) => set({ open: true, problemId }),
  close: () => set({ open: false }),
  setLanguage: (language) => set({ language }),
  setSource: (source) => set({ source }),
  setResult: (lastResult) => set({ lastResult }),
  setFocused: (focused) => set({ focused }),
  reset: () => set(initial),
}));
