"use client";

import { PolarAngleAxis, RadialBar, RadialBarChart } from "recharts";
import { type ChartConfig, ChartContainer } from "@/components/ui/chart";
import { chartColors, cssVar } from "@/lib/tokens";
import { clamp01, formatPercent } from "../format";

type Props = {
  label: string;
  /** 0–1, or null before the first answer has been scored. */
  value: number | null;
  animate: boolean;
};

/** One live gauge. The value and label are real text, so the gauge is never colour-only. */
export function RadialGauge({ label, value, animate }: Props) {
  const percent = value === null ? 0 : Math.round(clamp01(value) * 100);
  const text = value === null ? "—" : formatPercent(value);
  const config = { value: { label, color: chartColors[0] } } satisfies ChartConfig;

  return (
    <fieldset
      aria-label={value === null ? `${label}, waiting for first answer` : `${label}, ${text}`}
      className="m-0 flex flex-col items-center gap-xs border-0 p-0"
    >
      <div className="relative size-28">
        <ChartContainer
          config={config}
          className="aspect-square size-full"
          initialDimension={{ width: 112, height: 112 }}
        >
          <RadialBarChart
            data={[{ name: label, value: percent, fill: chartColors[0] }]}
            startAngle={90}
            endAngle={-270}
            innerRadius="74%"
            outerRadius="100%"
          >
            <PolarAngleAxis type="number" domain={[0, 100]} tick={false} axisLine={false} />
            <RadialBar
              dataKey="value"
              background={{ fill: cssVar("surface-3") }}
              cornerRadius={6}
              isAnimationActive={animate}
            />
          </RadialBarChart>
        </ChartContainer>
        <span className="absolute inset-0 flex items-center justify-center text-subhead font-semibold text-ink">
          {text}
        </span>
      </div>
      <span className="text-caption text-ink-muted">{label}</span>
    </fieldset>
  );
}
