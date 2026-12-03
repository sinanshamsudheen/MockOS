"use client";

import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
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
  type AdminContribution,
  ApiError,
  type ContributionDecisionRequestDecisionEnumKey,
  corpusListContributionsQueryKey,
  corpusListQuestionsQueryKey,
  corpusListReviewContributionsQueryKey,
  type Question,
  type QuestionUpdateRequest,
  questionUpdateRequestSchema,
  useCorpusDecideContribution,
  useCorpusDeleteQuestion,
  useCorpusListQuestions,
  useCorpusListReviewContributions,
  useCorpusUpdateQuestion,
  useIdentityGetMe,
} from "@/lib/api";
import { formatDate } from "./dates";

const REVIEW_QUERY = { status: "needs_review" } as const;

function isForbidden(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403;
}

/** FR-ADM-1: internal review queue and question bank. Gated on profile.is_admin, plus the API 403. */
export function AdminReviewScreen() {
  const me = useIdentityGetMe();

  if (me.isError) {
    return <AdminMessage>We could not check your access. Refresh to try again.</AdminMessage>;
  }
  if (!me.data) {
    return <Skeleton className="h-40 w-full" />;
  }
  if (me.data.profile?.is_admin !== true) {
    return <AdminsOnly />;
  }
  return <AdminWorkspace />;
}

function AdminWorkspace() {
  const queryClient = useQueryClient();
  const queue = useCorpusListReviewContributions({ query: REVIEW_QUERY });
  const decide = useCorpusDecideContribution();
  const [decisionError, setDecisionError] = useState<string | null>(null);

  if (queue.isError && isForbidden(queue.error)) return <AdminsOnly />;

  async function decideOn(
    item: AdminContribution,
    decision: ContributionDecisionRequestDecisionEnumKey,
  ) {
    setDecisionError(null);
    try {
      await decide.mutateAsync({
        path: { contribution_id: item.contribution_id },
        body: { decision },
      });
      await queryClient.invalidateQueries({
        queryKey: corpusListReviewContributionsQueryKey({ query: REVIEW_QUERY }),
      });
      await queryClient.invalidateQueries({ queryKey: corpusListContributionsQueryKey() });
    } catch (error) {
      setDecisionError(
        error instanceof ApiError
          ? (error.detail ?? error.message)
          : "Could not record the decision.",
      );
    }
  }

  return (
    <main className="mx-auto flex max-w-5xl flex-col gap-lg p-lg">
      <h1 className="text-headline text-ink">Admin review</h1>

      <Card>
        <CardHeader>
          <CardTitle>Contribution queue</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-md">
          {decisionError ? (
            <p role="alert" className="text-body-sm text-danger">
              {decisionError}
            </p>
          ) : null}
          {queue.isPending ? <Skeleton className="h-24 w-full" /> : null}
          {queue.isError && !isForbidden(queue.error) ? (
            <p role="alert" className="text-body-sm text-danger">
              Could not load the queue.
            </p>
          ) : null}
          {queue.data && queue.data.items.length === 0 ? (
            <p className="text-body-sm text-ink-muted">Nothing waiting for review.</p>
          ) : null}
          {queue.data && queue.data.items.length > 0 ? (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Company</TableHead>
                  <TableHead>Round</TableHead>
                  <TableHead>Submitted</TableHead>
                  <TableHead>Contribution</TableHead>
                  <TableHead>Decision</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {queue.data.items.map((item) => (
                  <TableRow key={item.contribution_id}>
                    <TableCell>{item.company_slug ?? "-"}</TableCell>
                    <TableCell>{item.round_type ?? "-"}</TableCell>
                    <TableCell>{formatDate(item.created_at)}</TableCell>
                    <TableCell className="max-w-md whitespace-normal">
                      <p className="line-clamp-3 text-body-sm text-ink-muted">{item.raw_text}</p>
                      {item.assessment ? (
                        <p className="text-caption text-ink-subtle">
                          Completeness {item.assessment.completeness} · Specificity{" "}
                          {item.assessment.specificity}
                        </p>
                      ) : null}
                    </TableCell>
                    <TableCell>
                      <div className="flex gap-xs">
                        <Button
                          type="button"
                          size="sm"
                          disabled={decide.isPending}
                          onClick={() => decideOn(item, "accept")}
                          aria-label={`Accept contribution from ${item.company_slug ?? "unknown company"}`}
                        >
                          Accept
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={decide.isPending}
                          onClick={() => decideOn(item, "reject")}
                          aria-label={`Reject contribution from ${item.company_slug ?? "unknown company"}`}
                        >
                          Reject
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : null}
        </CardContent>
      </Card>

      <QuestionBank />
    </main>
  );
}

type QuestionDraft = { prompt: string };

function QuestionBank() {
  const queryClient = useQueryClient();
  const questions = useCorpusListQuestions({ query: { limit: 50 } });
  const update = useCorpusUpdateQuestion();
  const remove = useCorpusDeleteQuestion();
  const [editingId, setEditingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<QuestionDraft>({ defaultValues: { prompt: "" } });

  function startEditing(question: Question) {
    setEditingId(question.id);
    setError(null);
    form.reset({ prompt: question.prompt });
  }

  async function saveEdit(question: Question, prompt: string) {
    const body: QuestionUpdateRequest = {
      branch: question.branch,
      company_slug: question.company_slug,
      difficulty: question.difficulty,
      prompt,
      reference_notes: question.reference_notes,
      round_type: question.round_type,
      topic: question.topic,
      verified: question.verified,
      year: question.year,
    };
    const parsed = questionUpdateRequestSchema.safeParse(body);
    if (!parsed.success) {
      setError(parsed.error.issues[0]?.message ?? "Check the question text.");
      return;
    }
    try {
      await update.mutateAsync({ path: { question_id: question.id }, body: parsed.data });
      setEditingId(null);
      await queryClient.invalidateQueries({
        queryKey: corpusListQuestionsQueryKey({ query: { limit: 50 } }),
      });
    } catch (err) {
      setError(
        err instanceof ApiError ? (err.detail ?? err.message) : "Could not save the question.",
      );
    }
  }

  async function deleteQuestion(question: Question) {
    setError(null);
    try {
      await remove.mutateAsync({ path: { question_id: question.id } });
      await queryClient.invalidateQueries({
        queryKey: corpusListQuestionsQueryKey({ query: { limit: 50 } }),
      });
    } catch (err) {
      setError(
        err instanceof ApiError ? (err.detail ?? err.message) : "Could not delete the question.",
      );
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Question bank</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-md">
        {error ? (
          <p role="alert" className="text-body-sm text-danger">
            {error}
          </p>
        ) : null}
        {questions.isPending ? <Skeleton className="h-24 w-full" /> : null}
        {questions.isError ? (
          <p role="alert" className="text-body-sm text-danger">
            Could not load the question bank.
          </p>
        ) : null}
        {questions.data && questions.data.items.length > 0 ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Topic</TableHead>
                <TableHead>Round</TableHead>
                <TableHead>Question</TableHead>
                <TableHead>Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {questions.data.items.map((question) => (
                <TableRow key={question.id}>
                  <TableCell>{question.topic}</TableCell>
                  <TableCell>{question.round_type}</TableCell>
                  <TableCell className="max-w-md whitespace-normal">
                    {editingId === question.id ? (
                      <form
                        className="flex flex-col gap-xs"
                        onSubmit={form.handleSubmit(({ prompt }) => saveEdit(question, prompt))}
                        noValidate
                      >
                        <Textarea
                          aria-label={`Question text for ${question.topic}`}
                          rows={3}
                          {...form.register("prompt")}
                        />
                        <div className="flex gap-xs">
                          <Button type="submit" size="sm" disabled={update.isPending}>
                            Save
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            variant="ghost"
                            onClick={() => setEditingId(null)}
                          >
                            Cancel
                          </Button>
                        </div>
                      </form>
                    ) : (
                      <span className="text-body-sm text-ink">{question.prompt}</span>
                    )}
                  </TableCell>
                  <TableCell>
                    <div className="flex gap-xs">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => startEditing(question)}
                      >
                        Edit
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="destructive"
                        disabled={remove.isPending}
                        onClick={() => deleteQuestion(question)}
                      >
                        Delete
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : null}
        {questions.data && questions.data.items.length === 0 ? (
          <p className="text-body-sm text-ink-muted">The question bank is empty.</p>
        ) : null}
      </CardContent>
    </Card>
  );
}

function AdminsOnly() {
  return <AdminMessage>Admins only. Ask an existing admin to grant you access.</AdminMessage>;
}

function AdminMessage({ children }: { children: ReactNode }) {
  return (
    <main className="mx-auto max-w-2xl p-lg">
      <output className="text-body text-ink-muted">{children}</output>
    </main>
  );
}
