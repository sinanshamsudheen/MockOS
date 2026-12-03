"use client";

import dynamic from "next/dynamic";

// WebGL + WebRTC + Web Audio: the whole room is client-only (docs/FRONTEND.md §1).
const BoardroomRoom = dynamic(() => import("./BoardroomRoom").then((m) => m.BoardroomRoom), {
  ssr: false,
  loading: () => <p className="p-xl text-ink-subtle">Preparing the boardroom…</p>,
});

export function BoardroomClient({ sessionId }: { sessionId: string }) {
  return <BoardroomRoom sessionId={sessionId} />;
}
