"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ContributionBanner } from "@/features/corpus";
import type { MeResponse, SessionSummary } from "@/lib/api";
import { useIdentityGetMe, useInterviewListSessions } from "@/lib/api";
import { formatDate } from "./dates";
import { GiftCodeRedeem } from "./GiftCodeRedeem";
import { modeLabel, sessionStatusLabel } from "./labels";

function accessSummary(access: MeResponse["access"]): string {
  if (!access.has_access) return "Your access has expired. Redeem a gift code to keep practising.";
  if (access.access_until === null) return "Standard access.";
  return `Access until ${formatDate(access.access_until)}.`;
}

function firstName(me: MeResponse): string {
  return me.profile?.full_name.split(" ")[0] ?? "there";
}

function SessionRow({ session }: { session: SessionSummary }) {
  const ready = session.status === "ended";
  return (
    <li className="flex flex-wrap items-center justify-between gap-md py-sm">
      <div className="flex flex-col gap-xxs">
        <span className="text-body text-ink">
          {modeLabel[session.mode]} · {formatDate(session.created_at)}
        </span>
        <Badge variant="outline">{sessionStatusLabel[session.status]}</Badge>
      </div>
      {ready ? (
        <div className="flex gap-xs">
          <Button asChild variant="outline" size="sm">
            <Link href={`/reports/${session.id}`}>View report</Link>
          </Button>
          <Button asChild variant="ghost" size="sm">
            <Link href={`/reports/${session.id}/ghost`}>Ghost Mode</Link>
          </Button>
        </div>
      ) : null}
    </li>
  );
}

/** Signed-in home: access window, start CTA, recent sessions, contribution banner, gift code. */
export function DashboardScreen() {
  const router = useRouter();
  const me = useIdentityGetMe();
  const sessions = useInterviewListSessions({ query: { limit: 5 } });
  const onboardingComplete = me.data?.onboarding_complete;

  useEffect(() => {
    if (onboardingComplete === false) router.replace("/onboarding");
  }, [onboardingComplete, router]);

  if (me.isError) {
    return (
      <main className="mx-auto max-w-4xl p-lg">
        <p role="alert" className="text-body text-danger">
          We could not load your account. Refresh to try again.
        </p>
      </main>
    );
  }

  if (!me.data || onboardingComplete === false) {
    return (
      <main className="mx-auto max-w-4xl p-lg" aria-busy="true">
        <Skeleton className="h-10 w-48" />
      </main>
    );
  }

  return (
    <main className="mx-auto flex max-w-4xl flex-col gap-lg p-lg">
      <header className="flex flex-wrap items-end justify-between gap-md">
        <div className="flex flex-col gap-xs">
          <h1 className="text-headline text-ink">Dashboard</h1>
          <p className="text-body text-ink-muted">Welcome back, {firstName(me.data)}.</p>
          <p className="text-body-sm text-ink-subtle">{accessSummary(me.data.access)}</p>
        </div>
        <Button asChild size="lg">
          <Link href="/interview/new">Start an interview</Link>
        </Button>
      </header>

      <ContributionBanner />

      <Card>
        <CardHeader>
          <CardTitle>Recent sessions</CardTitle>
        </CardHeader>
        <CardContent>
          {sessions.isPending ? <Skeleton className="h-16 w-full" /> : null}
          {sessions.isError ? (
            <p role="alert" className="text-body-sm text-danger">
              Could not load your sessions.
            </p>
          ) : null}
          {sessions.data && sessions.data.items.length === 0 ? (
            <p className="text-body-sm text-ink-muted">No sessions yet. Start one above.</p>
          ) : null}
          {sessions.data && sessions.data.items.length > 0 ? (
            <ul className="divide-y divide-hairline">
              {sessions.data.items.map((session) => (
                <SessionRow key={session.id} session={session} />
              ))}
            </ul>
          ) : null}
        </CardContent>
      </Card>

      <Card>
        <CardContent>
          <GiftCodeRedeem />
        </CardContent>
      </Card>
    </main>
  );
}
