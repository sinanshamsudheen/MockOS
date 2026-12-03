import { create } from "zustand";
import type { SessionNoticeMessage } from "@/lib/api";

export type NoticeCode = SessionNoticeMessage["code"];
export type Notice = SessionNoticeMessage & { id: number; at: number };

// Degraded-mode codes stay as a persistent banner until cleared (FR-UI-7).
export const PERSISTENT_NOTICE_CODES: readonly NoticeCode[] = [
  "tts_fallback",
  "stt_unavailable",
  "llm_unavailable",
  "reconnecting",
];

export type NoticeState = {
  notices: Notice[];
  /** Persistent degraded-mode banners keyed by code. */
  banners: Partial<Record<NoticeCode, Notice>>;
  push: (notice: SessionNoticeMessage) => Notice;
  clearBanner: (code: NoticeCode) => void;
  reset: () => void;
};

let nextId = 1;

export const useNoticeStore = create<NoticeState>()((set) => ({
  notices: [],
  banners: {},
  push: (message) => {
    const notice: Notice = { ...message, id: nextId++, at: Date.now() };
    set((s) => ({
      notices: [...s.notices, notice],
      banners: PERSISTENT_NOTICE_CODES.includes(message.code)
        ? { ...s.banners, [message.code]: notice }
        : s.banners,
    }));
    return notice;
  },
  clearBanner: (code) =>
    set((s) => {
      const { [code]: _removed, ...rest } = s.banners;
      return { banners: rest };
    }),
  reset: () => set({ notices: [], banners: {} }),
}));
