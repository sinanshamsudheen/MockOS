"use client";

import type { AnnotatedTurn } from "@/lib/api";
import { cn } from "@/lib/utils";
import { ANSWER_TONE, formatMs, NOT_SCORED_TONE, SPEAKER_LABEL } from "../format";
import { highlightSpans } from "./highlightSpans";

type Props = { turns: AnnotatedTurn[] };

/** FR-XRAY-1: candidate answers tagged green/yellow/red; FR-XRAY-2: fillers highlighted inline. */
export function AnnotatedTranscript({ turns }: Props) {
  const ordered = [...turns].sort((a, b) => a.seq - b.seq);
  return (
    <section aria-labelledby="annotated-transcript-heading" className="flex flex-col gap-md">
      <h2 id="annotated-transcript-heading" className="text-card-title text-ink">
        Annotated transcript
      </h2>
      <ol className="flex flex-col gap-sm">
        {ordered.map((turn) => (
          <TranscriptTurn key={turn.seq} turn={turn} />
        ))}
      </ol>
    </section>
  );
}

function TranscriptTurn({ turn }: { turn: AnnotatedTurn }) {
  const isCandidate = turn.speaker === "candidate";
  const tone = !isCandidate ? null : turn.color ? ANSWER_TONE[turn.color] : NOT_SCORED_TONE;
  const pieces = highlightSpans(turn.text, turn.filler_spans ?? []);

  return (
    <li
      data-testid="transcript-turn"
      data-seq={turn.seq}
      data-color={tone ? (turn.color ?? "unscored") : undefined}
      className={cn(
        "flex flex-col gap-xs rounded-lg border border-hairline border-l-4 bg-surface-1 p-md",
        tone ? tone.border : "border-l-hairline-strong",
      )}
    >
      <p className="flex flex-wrap items-center gap-sm text-caption text-ink-subtle">
        <span>{formatMs(turn.start_ms)}</span>
        <span>{SPEAKER_LABEL[turn.speaker]}</span>
        {tone ? (
          <span className={cn("inline-flex items-center gap-xxs font-medium", tone.text)}>
            <tone.Icon aria-hidden="true" className="size-3.5" />
            {tone.label}
          </span>
        ) : null}
        {turn.interrupted ? <span className="text-ink-muted">Interrupted</span> : null}
      </p>
      <p className="text-body text-ink">
        {pieces.map((piece, index) =>
          piece.filler ? (
            <mark
              // biome-ignore lint/suspicious/noArrayIndexKey: pieces are derived from text in order and never reordered
              key={index}
              title="Filler word"
              className="bg-transparent font-medium text-warning underline underline-offset-4"
            >
              {piece.text}
            </mark>
          ) : (
            // biome-ignore lint/suspicious/noArrayIndexKey: pieces are derived from text in order and never reordered
            <span key={index}>{piece.text}</span>
          ),
        )}
      </p>
    </li>
  );
}
