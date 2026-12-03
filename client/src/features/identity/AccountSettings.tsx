"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  ApiError,
  identityGetMeQueryKey,
  identityGetResumeQueryKey,
  useIdentityDeleteAccount,
  useIdentityDeleteResume,
  useIdentityGetMe,
  useIdentityGetResume,
  useIdentityUpdateConsent,
} from "@/lib/api";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { CorpusConsentSwitch } from "./CorpusConsentSwitch";

const DELETE_CONFIRMATION = "DELETE";

function isNotFound(error: unknown): boolean {
  return error instanceof ApiError && error.status === 404;
}

/** FR-ACC-3 (revoke consent), resume view/delete, and FR-ACC-5 (delete account). */
export function AccountSettings() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useIdentityGetMe();
  const resume = useIdentityGetResume();
  const updateConsent = useIdentityUpdateConsent();
  const deleteResume = useIdentityDeleteResume();
  const deleteAccount = useIdentityDeleteAccount();
  const [confirmText, setConfirmText] = useState("");
  const [actionError, setActionError] = useState<string | null>(null);

  async function setConsent(corpus_consent: boolean) {
    setActionError(null);
    try {
      await updateConsent.mutateAsync({ body: { corpus_consent } });
      await queryClient.invalidateQueries({ queryKey: identityGetMeQueryKey() });
    } catch {
      setActionError("Could not update your consent. Please try again.");
    }
  }

  async function removeResume() {
    setActionError(null);
    try {
      await deleteResume.mutateAsync();
      await queryClient.invalidateQueries({ queryKey: identityGetResumeQueryKey() });
    } catch {
      setActionError("Could not delete your resume. Please try again.");
    }
  }

  async function removeAccount() {
    setActionError(null);
    try {
      await deleteAccount.mutateAsync({ body: { confirm: DELETE_CONFIRMATION } });
    } catch {
      setActionError("Could not delete your account. Please try again.");
      return;
    }
    await getSupabaseBrowserClient().auth.signOut();
    router.push("/");
  }

  if (me.isError) {
    return (
      <p role="alert" className="text-body text-danger">
        We could not load your account settings.
      </p>
    );
  }

  if (!me.data) {
    return <Skeleton className="h-40 w-full" />;
  }

  const consent = me.data.profile?.corpus_consent ?? false;
  const resumeMissing = resume.isError && isNotFound(resume.error);

  return (
    <main className="mx-auto flex max-w-2xl flex-col gap-lg p-lg">
      <h1 className="text-headline text-ink">Settings</h1>

      {actionError ? (
        <p role="alert" className="text-body-sm text-danger">
          {actionError}
        </p>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Question bank consent</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-sm">
          <CorpusConsentSwitch
            id="settings-corpus-consent"
            checked={consent}
            disabled={updateConsent.isPending}
            onCheckedChange={setConsent}
          />
          <p className="text-caption text-ink-subtle">
            Turning this off stops future use of your sessions for the question bank.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Resume</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-sm">
          {resume.isPending ? <Skeleton className="h-10 w-full" /> : null}
          {resumeMissing ? (
            <p className="text-body-sm text-ink-muted">No resume uploaded.</p>
          ) : null}
          {resume.isError && !resumeMissing ? (
            <p role="alert" className="text-body-sm text-danger">
              Could not load your resume.
            </p>
          ) : null}
          {resume.data ? (
            <>
              <div className="flex items-center gap-xs">
                <span className="text-body-sm text-ink">Parsing status</span>
                <Badge variant="outline">{resume.data.parse_status}</Badge>
              </div>
              {resume.data.parsed?.skills?.length ? (
                <p className="text-body-sm text-ink-muted">
                  Skills: {resume.data.parsed.skills.join(", ")}
                </p>
              ) : null}
              <Button
                type="button"
                variant="outline"
                className="self-start"
                disabled={deleteResume.isPending}
                onClick={removeResume}
              >
                Delete resume
              </Button>
            </>
          ) : null}
        </CardContent>
      </Card>

      <Card className="border-danger">
        <CardHeader>
          <CardTitle>Delete account</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-sm">
          <p className="text-body-sm text-ink-muted">
            This permanently deletes your account and all your data. Type {DELETE_CONFIRMATION} to
            confirm.
          </p>
          <Label htmlFor="delete-confirm">Type {DELETE_CONFIRMATION} to confirm</Label>
          <Input
            id="delete-confirm"
            autoComplete="off"
            className="max-w-xs"
            value={confirmText}
            onChange={(event) => setConfirmText(event.target.value)}
          />
          <Button
            type="button"
            variant="destructive"
            className="self-start"
            disabled={confirmText !== DELETE_CONFIRMATION || deleteAccount.isPending}
            onClick={removeAccount}
          >
            Delete my account
          </Button>
        </CardContent>
      </Card>
    </main>
  );
}
