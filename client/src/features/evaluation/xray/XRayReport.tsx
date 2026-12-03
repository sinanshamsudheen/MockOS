"use client";

import type { ReactNode } from "react";
import { useId } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { ReportSections } from "../types";
import { AnnotatedTranscript } from "./AnnotatedTranscript";
import { CompetencyRadar } from "./CompetencyRadar";
import { MetricTiles } from "./MetricTiles";
import { MomentOfLossCard } from "./MomentOfLossCard";

type Props = {
  report: ReportSections;
  /** Owner-only actions (share, Ghost Mode). The public shared report passes nothing. */
  controls?: ReactNode;
};

/** The X-Ray report body (FR-XRAY-1..4). Presentational: data arrives as props. */
export function XRayReport({ report, controls }: Props) {
  const headingId = useId();
  return (
    <section data-testid="xray-report" aria-labelledby={headingId} className="flex flex-col gap-lg">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <h1 id={headingId} className="text-headline text-ink">
          X-Ray report
        </h1>
        {controls ? <div className="flex flex-wrap items-center gap-sm">{controls}</div> : null}
      </header>
      {report.narrative ? (
        <Card className="rounded-lg border-hairline bg-surface-1">
          <CardHeader>
            <CardTitle className="text-card-title text-ink">Summary</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-md">
            <p className="text-body text-ink">{report.narrative.summary}</p>
            <div className="grid grid-cols-1 gap-md md:grid-cols-2">
              <NarrativeList title="Strengths" items={report.narrative.strengths} />
              <NarrativeList title="To improve" items={report.narrative.improvements} />
            </div>
          </CardContent>
        </Card>
      ) : null}
      {report.metrics ? <MetricTiles metrics={report.metrics} /> : null}
      {report.radar ? <CompetencyRadar radar={report.radar} /> : null}
      {report.moment_of_loss ? (
        <MomentOfLossCard moment={report.moment_of_loss} />
      ) : (
        <p className="text-body-sm text-ink-muted">
          No Moment of Loss was recorded for this session.
        </p>
      )}
      {report.annotated_transcript ? (
        <AnnotatedTranscript turns={report.annotated_transcript} />
      ) : null}
    </section>
  );
}

function NarrativeList({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <div>
      <h3 className="mb-xs text-body-sm font-medium text-ink">{title}</h3>
      <ul className="flex list-disc flex-col gap-xs pl-lg text-body-sm text-ink-muted">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}
