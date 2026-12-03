"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import {
  ApiError,
  type ContributionCreateRequest,
  type ContributionResponse,
  contributionCreateRequestSchema,
  corpusListContributionsQueryKey,
  useCorpusCreateContribution,
  useCorpusListContributions,
  useInterviewListModes,
} from "@/lib/api";
import { formatDate } from "./dates";
import { contributionStatusClass, contributionStatusLabel } from "./labels";

/** Generated contribution body with friendlier messages; fields are replaced, not re-checked. */
const CONTRIBUTION_FORM_SCHEMA = contributionCreateRequestSchema.extend({
  company_slug: z.string().min(1, { error: "Choose the company." }),
  round_type: z
    .string()
    .trim()
    .min(1, { error: "Say which round it was, e.g. Technical 1." })
    .max(40, { error: "Keep the round name under 40 characters." }),
  raw_text: z
    .string()
    .trim()
    .min(20, { error: "Add at least 20 characters so the review has enough detail." })
    .max(20000, { error: "Keep it under 20,000 characters." }),
});

const STATUS_COPY: Record<ContributionResponse["status"], string> = {
  pending: "Thanks, your contribution is pending.",
  accepted: "Thanks. Your contribution was accepted.",
  needs_review: "Thanks. A reviewer will look at this before it is published.",
  rejected: "Thanks, but this contribution could not be accepted.",
};

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail ?? error.message;
  return "Something went wrong. Please try again.";
}

/** FR-CORP-4: submit remembered interview questions and show the review outcome and gift code. */
export function ContributeScreen() {
  const queryClient = useQueryClient();
  const modes = useInterviewListModes();
  const create = useCorpusCreateContribution();
  const contributions = useCorpusListContributions();
  const [result, setResult] = useState<ContributionResponse | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const companies = modes.data?.companies ?? [];
  const companyName = new Map(companies.map((company) => [company.slug, company.name]));

  const form = useForm<ContributionCreateRequest>({
    resolver: zodResolver(CONTRIBUTION_FORM_SCHEMA),
    defaultValues: { company_slug: "", round_type: "", raw_text: "" },
  });
  const { errors, isSubmitting } = form.formState;

  async function onSubmit(values: ContributionCreateRequest) {
    setSubmitError(null);
    try {
      const created = await create.mutateAsync({ body: values });
      setResult(created);
      form.reset({ company_slug: values.company_slug, round_type: "", raw_text: "" });
      await queryClient.invalidateQueries({ queryKey: corpusListContributionsQueryKey() });
    } catch (error) {
      setSubmitError(errorMessage(error));
    }
  }

  return (
    <main className="mx-auto flex max-w-3xl flex-col gap-lg p-lg">
      <header className="flex flex-col gap-xs">
        <h1 className="text-headline text-ink">Contribute interview questions</h1>
        <p className="text-body text-ink-muted">
          Paste the questions you remember. Good contributions earn a gift code: 2 weeks of Full
          Panel to share with a junior.
        </p>
      </header>

      <Card>
        <CardHeader>
          <CardTitle>New contribution</CardTitle>
        </CardHeader>
        <CardContent>
          <form className="flex flex-col gap-md" onSubmit={form.handleSubmit(onSubmit)} noValidate>
            <div className="flex flex-col gap-xs">
              <Label htmlFor="contribution-company">Company</Label>
              <select
                id="contribution-company"
                className="h-9 rounded-md border border-hairline bg-surface-1 px-sm text-body text-ink"
                aria-invalid={errors.company_slug ? true : undefined}
                aria-describedby={errors.company_slug ? "contribution-company-error" : undefined}
                {...form.register("company_slug")}
              >
                <option value="">Select a company</option>
                {companies.map((company) => (
                  <option key={company.slug} value={company.slug}>
                    {company.name}
                  </option>
                ))}
              </select>
              <FieldError id="contribution-company-error" message={errors.company_slug?.message} />
            </div>

            <div className="flex flex-col gap-xs">
              <Label htmlFor="contribution-round">Round</Label>
              <Input
                id="contribution-round"
                placeholder="e.g. Technical 1"
                aria-invalid={errors.round_type ? true : undefined}
                aria-describedby={errors.round_type ? "contribution-round-error" : undefined}
                {...form.register("round_type")}
              />
              <FieldError id="contribution-round-error" message={errors.round_type?.message} />
            </div>

            <div className="flex flex-col gap-xs">
              <Label htmlFor="contribution-text">Questions you remember</Label>
              <Textarea
                id="contribution-text"
                rows={8}
                aria-invalid={errors.raw_text ? true : undefined}
                aria-describedby={errors.raw_text ? "contribution-text-error" : undefined}
                {...form.register("raw_text")}
              />
              <FieldError id="contribution-text-error" message={errors.raw_text?.message} />
            </div>

            <Button type="submit" disabled={isSubmitting} className="self-start">
              Submit contribution
            </Button>
          </form>

          {submitError ? (
            <p role="alert" className="mt-md text-body-sm text-danger">
              {submitError}
            </p>
          ) : null}

          {result ? <ContributionOutcome contribution={result} /> : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Your contributions</CardTitle>
        </CardHeader>
        <CardContent>
          {contributions.isPending ? <Skeleton className="h-24 w-full" /> : null}
          {contributions.isError ? (
            <p role="alert" className="text-body-sm text-danger">
              Could not load your contributions.
            </p>
          ) : null}
          {contributions.data && contributions.data.items.length === 0 ? (
            <p className="text-body-sm text-ink-muted">You have not contributed yet.</p>
          ) : null}
          {contributions.data && contributions.data.items.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Company</TableHead>
                  <TableHead>Round</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Submitted</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {contributions.data.items.map((item) => (
                  <TableRow key={item.contribution_id}>
                    <TableCell>
                      {item.company_slug
                        ? (companyName.get(item.company_slug) ?? item.company_slug)
                        : "-"}
                    </TableCell>
                    <TableCell>{item.round_type ?? "-"}</TableCell>
                    <TableCell>
                      <span className={contributionStatusClass[item.status]}>
                        {contributionStatusLabel[item.status]}
                      </span>
                    </TableCell>
                    <TableCell>{formatDate(item.created_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : null}
        </CardContent>
      </Card>
    </main>
  );
}

function ContributionOutcome({ contribution }: { contribution: ContributionResponse }) {
  const [copied, setCopied] = useState(false);

  async function copyGiftCode(code: string) {
    await navigator.clipboard?.writeText(code);
    setCopied(true);
  }

  return (
    <section
      aria-live="polite"
      className="mt-lg flex flex-col gap-sm rounded-lg border border-hairline p-md"
    >
      <div className="flex items-center gap-xs">
        <Badge variant="outline" className={contributionStatusClass[contribution.status]}>
          {contributionStatusLabel[contribution.status]}
        </Badge>
      </div>
      <p className="text-body text-ink">{STATUS_COPY[contribution.status]}</p>
      {contribution.feedback ? (
        <p className="text-body-sm text-ink-muted">{contribution.feedback}</p>
      ) : null}
      {contribution.gift_code ? (
        <div className="flex flex-wrap items-center gap-xs">
          <span className="text-body-sm text-ink">Gift code for a junior:</span>
          <code className="rounded-sm bg-surface-2 px-xs py-xxs text-body-sm text-ink">
            {contribution.gift_code}
          </code>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => copyGiftCode(contribution.gift_code ?? "")}
          >
            {copied ? "Copied" : "Copy gift code"}
          </Button>
        </div>
      ) : null}
    </section>
  );
}

function FieldError({ id, message }: { id: string; message: string | undefined }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="text-caption text-danger">
      {message}
    </p>
  );
}
