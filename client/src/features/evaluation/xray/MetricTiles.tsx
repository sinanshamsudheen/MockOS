"use client";

import type { ReactNode } from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { ReportMetrics } from "@/lib/api";
import { cn } from "@/lib/utils";
import { clamp01, formatPercent } from "../format";

/** Scale of the pace bar: the bar spans 0 to this many wpm. */
const PACE_SCALE_MAX_WPM = 200;

type Props = { metrics: ReportMetrics };

/** FR-XRAY-2 metric tiles: confidence, filler count, technical accuracy, pace vs. target band. */
export function MetricTiles({ metrics }: Props) {
  return (
    <section
      aria-label="Key metrics"
      className="grid grid-cols-1 gap-md sm:grid-cols-2 xl:grid-cols-4"
    >
      <Tile label="Confidence" value={formatPercent(metrics.confidence_score)} />
      <FillerTile metrics={metrics} />
      <Tile label="Technical accuracy" value={`${Math.round(metrics.technical_accuracy_pct)}%`} />
      <PaceTile metrics={metrics} />
    </section>
  );
}

function Tile({ label, value, children }: { label: string; value: string; children?: ReactNode }) {
  return (
    <Card className="gap-sm rounded-lg border-hairline bg-surface-1 py-md">
      <CardHeader className="px-md">
        <CardDescription className="text-caption text-ink-subtle">{label}</CardDescription>
        <CardTitle className="text-headline text-ink">{value}</CardTitle>
      </CardHeader>
      {children ? (
        <CardContent className="px-md text-body-sm text-ink-muted">{children}</CardContent>
      ) : null}
    </Card>
  );
}

function FillerTile({ metrics }: Props) {
  return (
    <Tile label="Filler words" value={String(metrics.filler_count)}>
      {metrics.fillers.length > 0 ? (
        <ul className="flex flex-wrap gap-xs">
          {metrics.fillers.map((filler) => (
            <li
              key={filler.phrase}
              className="rounded-pill border border-hairline px-sm text-caption"
            >
              {filler.phrase} × {filler.count}
            </li>
          ))}
        </ul>
      ) : (
        <span>No filler words detected.</span>
      )}
    </Tile>
  );
}

const pct = (wpm: number) => `${(clamp01(wpm / PACE_SCALE_MAX_WPM) * 100).toFixed(2)}%`;

function PaceTile({ metrics }: Props) {
  const { pace_wpm: wpm, pace_target_min_wpm: min, pace_target_max_wpm: max } = metrics;
  const verdict = wpm < min ? "Below target" : wpm > max ? "Above target" : "Within target";
  const onTarget = verdict === "Within target";

  return (
    <Tile label="Pace" value={`${Math.round(wpm)} wpm`}>
      <div className="flex flex-col gap-xs">
        <span className={cn("font-medium", onTarget ? "text-success" : "text-warning")}>
          {verdict} ({min}–{max} wpm)
        </span>
        <div className="relative h-2 rounded-pill bg-surface-3" aria-hidden="true">
          <div
            className="absolute inset-y-0 rounded-pill bg-success/40"
            style={{
              left: pct(min),
              width: `${Math.max(0, ((max - min) / PACE_SCALE_MAX_WPM) * 100).toFixed(2)}%`,
            }}
          />
          <div className="absolute -top-0.5 h-3 w-0.5 bg-ink" style={{ left: pct(wpm) }} />
        </div>
      </div>
    </Tile>
  );
}
