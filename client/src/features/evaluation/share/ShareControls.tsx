"use client";

import { useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError, useEvaluationCreateShare, useEvaluationRevokeShare } from "@/lib/api";

type ShareState = { url: string | null; active: boolean };

type Props = {
  sessionId: string;
  /** From ReportResponse.shared; the URL itself is only returned by the create call. */
  initiallyShared: boolean;
};

/** FR-XRAY-6: opt-in read-only link. Create (or re-show) the link, copy it, or revoke it. */
export function ShareControls({ sessionId, initiallyShared }: Props) {
  const [share, setShare] = useState<ShareState>({ url: null, active: initiallyShared });
  const [copied, setCopied] = useState(false);

  const createShare = useEvaluationCreateShare({
    mutation: {
      onSuccess: (data) => {
        setShare({ url: data.url, active: true });
        setCopied(false);
      },
    },
  });
  const revokeShare = useEvaluationRevokeShare({
    mutation: {
      onSuccess: () => {
        setShare({ url: null, active: false });
        setCopied(false);
      },
    },
  });

  const path = { path: { session_id: sessionId } };
  const busy = createShare.isPending || revokeShare.isPending;
  const error = createShare.error ?? revokeShare.error;

  async function copyLink(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-sm">
      {share.active ? null : (
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => createShare.mutate(path)}
        >
          Create share link
        </Button>
      )}
      {share.active && share.url === null ? (
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => createShare.mutate(path)}
        >
          Show share link
        </Button>
      ) : null}
      {share.active && share.url !== null ? (
        <>
          <Input
            readOnly
            aria-label="Share link"
            value={share.url}
            onFocus={(event) => event.currentTarget.select()}
            className="min-w-64 flex-1 text-body-sm"
          />
          <Button variant="secondary" size="sm" onClick={() => copyLink(share.url ?? "")}>
            {copied ? "Copied" : "Copy link"}
          </Button>
        </>
      ) : null}
      {share.active ? (
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => revokeShare.mutate(path)}>
          Revoke link
        </Button>
      ) : null}
      {error ? (
        <Alert variant="destructive" className="w-full">
          <AlertDescription>
            {error instanceof ApiError ? error.message : "Could not update the share link."}
          </AlertDescription>
        </Alert>
      ) : null}
    </div>
  );
}
