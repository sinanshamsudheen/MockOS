"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { usePrefersReducedMotion } from "@/lib/motion";
import { cn } from "@/lib/utils";
import { useMetricsStore } from "@/stores";
import { formatPercent } from "../format";
import { RadialGauge } from "./RadialGauge";

type Props = { className?: string };

/** FR-UI-6: collapsible live gauges for Confidence, Clarity and Technical Accuracy (0–1 store values). */
export function LiveMetricsSidebar({ className }: Props) {
  const confidence = useMetricsStore((s) => s.confidence);
  const clarity = useMetricsStore((s) => s.clarity);
  const technicalAccuracy = useMetricsStore((s) => s.technicalAccuracy);
  const reduced = usePrefersReducedMotion();
  const [open, setOpen] = useState(true);

  const gauges = [
    { key: "confidence", label: "Confidence", value: confidence },
    { key: "clarity", label: "Clarity", value: clarity },
    { key: "technicalAccuracy", label: "Technical accuracy", value: technicalAccuracy },
  ] as const;
  const hasAnyValue = gauges.some((g) => g.value !== null);
  // Single sentence for screen readers; mounted outside the collapsible so it survives collapse.
  const summary = hasAnyValue
    ? gauges
        .map((g) => `${g.label} ${g.value === null ? "not yet scored" : formatPercent(g.value)}`)
        .join(". ")
    : "Waiting for first answer";

  return (
    <aside
      aria-label="Live metrics"
      className={cn("w-56 rounded-lg border border-hairline bg-surface-1 p-md", className)}
    >
      <Collapsible open={open} onOpenChange={setOpen} className="flex flex-col gap-md">
        <div className="flex items-center justify-between">
          <h2 className="text-eyebrow text-ink-subtle">Live metrics</h2>
          <CollapsibleTrigger asChild>
            <Button variant="ghost" size="sm">
              {open ? "Hide" : "Show"}
            </Button>
          </CollapsibleTrigger>
        </div>
        <output aria-live="polite" className="sr-only">
          {summary}
        </output>
        <CollapsibleContent className="flex flex-col items-center gap-md">
          {hasAnyValue ? (
            gauges.map((g) => (
              <RadialGauge key={g.key} label={g.label} value={g.value} animate={!reduced} />
            ))
          ) : (
            <p className="text-body-sm text-ink-muted">Waiting for first answer…</p>
          )}
        </CollapsibleContent>
      </Collapsible>
    </aside>
  );
}
