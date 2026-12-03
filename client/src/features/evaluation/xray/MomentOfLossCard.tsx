"use client";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { MomentOfLoss } from "@/lib/api";
import { AGENT_TONE, formatMs, formatPercent } from "../format";

type Props = { moment: MomentOfLoss };

/** FR-XRAY-4: largest single-turn quality drop, the exact sentence, and the next agent action. */
export function MomentOfLossCard({ moment }: Props) {
  const points = Math.round(Math.abs(moment.drop) * 100);
  return (
    <Card
      aria-labelledby="moment-of-loss-heading"
      className="rounded-lg border-hairline bg-surface-1"
    >
      <CardHeader>
        <CardTitle id="moment-of-loss-heading" className="text-card-title text-ink">
          Moment of Loss
        </CardTitle>
        <CardDescription className="text-body-sm text-ink-subtle">
          Largest single-turn drop at {formatMs(moment.t_ms)}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-md">
        <blockquote className="border-l-2 border-l-danger pl-md text-body text-ink">
          “{moment.sentence}”
        </blockquote>
        <p className="text-body-sm text-ink-muted">
          Quality fell from {formatPercent(moment.quality_before)} to{" "}
          {formatPercent(moment.quality_after)} ({points} points).
        </p>
        <p className="text-body-sm text-ink">
          <span className="font-medium">Next agent: </span>
          {moment.next_agent ? AGENT_TONE[moment.next_agent].label : "None recorded"}
        </p>
        <p className="text-body-sm text-ink-muted">
          {moment.next_agent_action ?? "No follow-up action was recorded."}
        </p>
      </CardContent>
    </Card>
  );
}
