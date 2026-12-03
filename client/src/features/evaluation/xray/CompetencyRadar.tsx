"use client";

import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  RadarChart,
  Radar as RadarSeries,
} from "recharts";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  type ChartConfig,
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
} from "@/components/ui/chart";
import type { Radar } from "@/lib/api";
import { usePrefersReducedMotion } from "@/lib/motion";
import { chartColors, cssVar } from "@/lib/tokens";
import { AXIS_LABEL } from "../format";

type Props = { radar: Radar };

/** FR-XRAY-3: six-axis competency radar, candidate vs. company baseline, with a text table alongside. */
export function CompetencyRadar({ radar }: Props) {
  const reduced = usePrefersReducedMotion();
  const data = radar.axes.map((a) => ({
    axis: AXIS_LABEL[a.axis],
    candidate: Math.round(a.score * 100),
    baseline: Math.round(a.baseline * 100),
  }));
  const config = {
    candidate: { label: "You", color: chartColors[0] },
    baseline: { label: radar.baseline_label, color: chartColors[1] },
  } satisfies ChartConfig;

  return (
    <Card className="rounded-lg border-hairline bg-surface-1">
      <CardHeader>
        <CardTitle className="text-card-title text-ink">Competency radar</CardTitle>
        <CardDescription className="text-body-sm text-ink-subtle">
          Compared with {radar.baseline_label}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid grid-cols-1 gap-lg lg:grid-cols-2">
        <ChartContainer
          config={config}
          className="mx-auto aspect-square w-full max-w-sm"
          aria-label="Competency radar chart"
        >
          <RadarChart data={data} outerRadius="72%">
            <PolarGrid stroke={cssVar("hairline-strong")} />
            <PolarAngleAxis dataKey="axis" tick={{ fill: cssVar("ink-muted"), fontSize: 12 }} />
            <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
            <RadarSeries
              name="baseline"
              dataKey="baseline"
              stroke={chartColors[1]}
              fill={chartColors[1]}
              fillOpacity={0.08}
              strokeDasharray="4 3"
              isAnimationActive={!reduced}
            />
            <RadarSeries
              name="candidate"
              dataKey="candidate"
              stroke={chartColors[0]}
              fill={chartColors[0]}
              fillOpacity={0.25}
              isAnimationActive={!reduced}
            />
            <ChartTooltip content={<ChartTooltipContent />} />
            <ChartLegend content={<ChartLegendContent />} />
          </RadarChart>
        </ChartContainer>
        <table className="w-full text-body-sm">
          <caption className="mb-sm text-left text-caption text-ink-subtle">
            Scores by axis (0–100) with justification
          </caption>
          <thead className="text-left text-caption text-ink-subtle">
            <tr>
              <th scope="col" className="py-xs pr-sm font-medium">
                Axis
              </th>
              <th scope="col" className="py-xs pr-sm font-medium">
                You
              </th>
              <th scope="col" className="py-xs pr-sm font-medium">
                {radar.baseline_label}
              </th>
            </tr>
          </thead>
          <tbody>
            {radar.axes.map((a) => (
              <tr key={a.axis} className="border-t border-hairline align-top">
                <th scope="row" className="py-sm pr-sm text-left font-medium text-ink">
                  {AXIS_LABEL[a.axis]}
                  <span className="mt-xxs block font-normal text-ink-muted">{a.justification}</span>
                </th>
                <td className="py-sm pr-sm text-ink">{Math.round(a.score * 100)}</td>
                <td className="py-sm pr-sm text-ink-muted">{Math.round(a.baseline * 100)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </CardContent>
    </Card>
  );
}
