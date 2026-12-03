"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { AnnotatedTurn, ThoughtAgentKey, ThoughtEvent } from "@/lib/api";
import { prefersReducedMotion } from "@/lib/motion";
import { cn } from "@/lib/utils";
import {
  AGENT_ORDER,
  AGENT_TONE,
  formatMetric,
  formatMs,
  humanize,
  isThoughtAgent,
  KIND_LABEL,
  SPEAKER_LABEL,
} from "../format";

type Props = {
  transcript: AnnotatedTurn[];
  thoughtEvents: ThoughtEvent[];
  /** Session-relative ms of the Moment of Loss; null when the report has none. */
  momentOfLossTMs: number | null;
};

/** The turn that contains `t`, else the nearest turn by start time. */
function turnAt(sorted: AnnotatedTurn[], t: number): AnnotatedTurn | undefined {
  const containing = sorted.find((turn) => turn.start_ms <= t && t <= turn.end_ms);
  if (containing) return containing;
  return sorted.reduce<AnnotatedTurn | undefined>((best, turn) => {
    if (!best) return turn;
    return Math.abs(turn.start_ms - t) < Math.abs(best.start_ms - t) ? turn : best;
  }, undefined);
}

/** Each event is anchored to the last turn that started at or before its t_ms. */
function anchorSeq(sorted: AnnotatedTurn[], t: number): number | undefined {
  let anchor: number | undefined;
  for (const turn of sorted) {
    if (turn.start_ms <= t) anchor = turn.seq;
  }
  return anchor ?? sorted[0]?.seq;
}

/**
 * FR-GHOST-1: transcript timeline with thought bubbles in per-agent lanes, anchored at t_ms.
 * FR-GHOST-2: agent filter chips and "Jump to Moment of Loss". Every event is rendered (FR-GHOST-3).
 */
export function GhostTimeline({ transcript, thoughtEvents, momentOfLossTMs }: Props) {
  const [selected, setSelected] = useState<ThoughtAgentKey[]>([...AGENT_ORDER]);
  const rowRefs = useRef(new Map<number, HTMLLIElement>());

  const turns = [...transcript].sort((a, b) => a.start_ms - b.start_ms || a.seq - b.seq);
  const eventsBySeq = new Map<number, ThoughtEvent[]>();
  const unanchored: ThoughtEvent[] = [];
  for (const event of [...thoughtEvents].sort((a, b) => a.t_ms - b.t_ms)) {
    const seq = anchorSeq(turns, event.t_ms);
    if (seq === undefined) {
      unanchored.push(event);
      continue;
    }
    eventsBySeq.set(seq, [...(eventsBySeq.get(seq) ?? []), event]);
  }

  function jumpToMoment() {
    if (momentOfLossTMs === null) return;
    const target = turnAt(turns, momentOfLossTMs);
    const row = target ? rowRefs.current.get(target.seq) : undefined;
    if (!row) return;
    row.scrollIntoView({
      block: "center",
      behavior: prefersReducedMotion() ? "auto" : "smooth",
    });
    row.focus({ preventScroll: true });
  }

  const visible = (event: ThoughtEvent) => selected.includes(event.agent);

  return (
    <div className="flex flex-col gap-md">
      <div className="flex flex-wrap items-center justify-between gap-md">
        <ToggleGroup
          type="multiple"
          variant="outline"
          size="sm"
          aria-label="Show thought bubbles for"
          value={selected}
          onValueChange={(values) => setSelected(values.filter(isThoughtAgent))}
        >
          {AGENT_ORDER.map((agent) => (
            <ToggleGroupItem key={agent} value={agent}>
              {AGENT_TONE[agent].label}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <Button
          variant="outline"
          size="sm"
          disabled={momentOfLossTMs === null}
          onClick={jumpToMoment}
        >
          Jump to Moment of Loss
        </Button>
      </div>

      <div
        aria-hidden="true"
        className="sticky top-0 z-10 grid grid-cols-[minmax(0,2fr)_repeat(4,minmax(0,1fr))] gap-sm bg-canvas py-xs text-caption text-ink-subtle"
      >
        <span>Transcript</span>
        {AGENT_ORDER.map((agent) => (
          <span key={agent}>{AGENT_TONE[agent].label}</span>
        ))}
      </div>

      <ol
        aria-label="Ghost Mode timeline"
        data-testid="ghost-timeline"
        className="flex flex-col gap-sm"
      >
        {turns.map((turn) => {
          const events = eventsBySeq.get(turn.seq) ?? [];
          return (
            <li
              key={turn.seq}
              id={`turn-${turn.seq}`}
              data-seq={turn.seq}
              tabIndex={-1}
              ref={(el) => {
                if (el) rowRefs.current.set(turn.seq, el);
                else rowRefs.current.delete(turn.seq);
              }}
              className="grid scroll-mt-xxl grid-cols-[minmax(0,2fr)_repeat(4,minmax(0,1fr))] gap-sm rounded-lg focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
              <div className="flex flex-col gap-xxs rounded-lg border border-hairline bg-surface-1 p-md">
                <span className="text-caption text-ink-subtle">
                  {formatMs(turn.start_ms)} · {SPEAKER_LABEL[turn.speaker]}
                </span>
                <p className="text-body-sm text-ink">{turn.text}</p>
              </div>
              {AGENT_ORDER.map((agent) => (
                <div key={agent} className="flex flex-col gap-sm">
                  {events
                    .filter((event) => event.agent === agent && visible(event))
                    .map((event) => (
                      <Bubble key={`${event.t_ms}-${event.kind}-${event.trigger}`} event={event} />
                    ))}
                </div>
              ))}
            </li>
          );
        })}
      </ol>

      {unanchored.length > 0 ? (
        <section aria-label="Events before the transcript" className="flex flex-col gap-sm">
          {unanchored.filter(visible).map((event) => (
            <Bubble key={`${event.t_ms}-${event.kind}-${event.trigger}`} event={event} />
          ))}
        </section>
      ) : null}
    </div>
  );
}

function Bubble({ event }: { event: ThoughtEvent }) {
  const tone = AGENT_TONE[event.agent];
  const metrics = Object.entries(event.metrics ?? {});
  return (
    <article
      // biome-ignore lint/a11y/noNoninteractiveTabindex: bubbles are keyboard-reachable so every thought is readable without a pointer
      tabIndex={0}
      data-testid="thought-bubble"
      data-agent={event.agent}
      data-kind={event.kind}
      data-t-ms={event.t_ms}
      className={cn(
        "flex flex-col gap-xxs rounded-lg border border-hairline border-l-4 bg-surface-2 p-sm text-body-sm focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
        tone.border,
      )}
    >
      <p className="flex flex-wrap items-center gap-xs text-caption">
        <span className={cn("font-medium", tone.text)}>{tone.label}</span>
        <span className="text-ink-subtle">{formatMs(event.t_ms)}</span>
      </p>
      <p className="font-medium text-ink">
        {KIND_LABEL[event.kind]} · {humanize(event.trigger)}
      </p>
      <p className="text-ink-muted">{event.internal_reasoning}</p>
      {event.target_claim ? (
        <p className="text-caption text-ink-subtle">Claim: “{event.target_claim}”</p>
      ) : null}
      {metrics.length > 0 ? (
        <dl className="flex flex-wrap gap-x-sm text-caption text-ink-subtle">
          {metrics.map(([key, value]) => (
            <div key={key} className="flex gap-xxs">
              <dt>{humanize(key)}:</dt>
              <dd className="text-ink-muted">{formatMetric(value)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </article>
  );
}
