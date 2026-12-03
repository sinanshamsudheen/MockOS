"use client";

import { useTranscriptStore } from "@/stores";
import type { Speaker } from "@/stores/types";

// Literal class strings so Tailwind generates them; colour is never the only speaker cue.
const SPEAKER_CLASS: Record<Speaker, string> = {
  technical: "text-agent-technical",
  hr: "text-agent-hr",
  stress: "text-agent-stress",
  candidate: "text-agent-candidate",
};

const SPEAKER_LABEL: Record<Speaker, string> = {
  technical: "Technical Lead",
  hr: "HR Manager",
  stress: "Stress Tester",
  candidate: "You",
};

/** Last two caption lines, with speaker names (FR-VOICE-7, NFR-A11Y-1). */
export function Captions() {
  const segments = useTranscriptStore((s) => s.segments);
  const partial = useTranscriptStore((s) => s.partial);
  const lines = [...segments, ...(partial ? [{ id: -1, ...partial }] : [])].slice(-2);

  return (
    <div
      data-testid="captions"
      role="log"
      aria-live="polite"
      aria-label="Captions"
      className="flex min-h-12 flex-col gap-xs text-body-sm text-ink"
    >
      {lines.map((line) => (
        <p key={line.id}>
          <span className={`font-semibold ${SPEAKER_CLASS[line.speaker]}`}>
            {SPEAKER_LABEL[line.speaker]}:
          </span>{" "}
          {line.text}
        </p>
      ))}
    </div>
  );
}
