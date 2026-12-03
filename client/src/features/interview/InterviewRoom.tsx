"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useVoiceActions, VoiceProvider } from "@/features/voice";
import {
  type IceServer,
  useInterviewEndSession,
  useInterviewGetSession,
  useInterviewResumeSession,
} from "@/lib/api";
import { resetSessionStores, useEditorStore, useNoticeStore, useRoomStore } from "@/stores";
import { Captions } from "./Captions";
import { describeSessionError } from "./errors";
import { recallIceServers, rememberIceServers } from "./iceStorage";

export type InterviewRoomProps = {
  sessionId: string;
  /** The 3D boardroom (the lead's scene slot). */
  scene: ReactNode;
  /** Right column: live metrics sidebar. */
  sidebar?: ReactNode;
  /** Left slide-in column: code editor, shown while the editor store is open. */
  codePanel?: ReactNode;
  /** False until the scene has loaded; the intro starts after client.ready. Defaults to true. */
  sceneReady?: boolean;
};

const PHASE_LABELS = {
  intro: "Introduction",
  aptitude: "Aptitude",
  dsa: "DSA round",
  coding: "Coding round",
  system_design: "System design",
  core: "Core round",
  hr: "HR round",
  closing: "Closing",
} as const;

/** Non-live states sit outside the full-bleed room, so they carry the app page padding themselves. */
const STANDALONE = "mx-auto flex w-full max-w-content flex-col gap-md px-lg py-xl";

/** Client-only room. Mounts the voice connection only once the session is live (ARCHITECTURE §2.3). */
export function InterviewRoom(props: InterviewRoomProps) {
  const { sessionId } = props;
  const detail = useInterviewGetSession({ path: { session_id: sessionId } });

  if (detail.isPending) return <Skeleton className="h-dvh w-full" />;
  if (detail.isError || !detail.data) {
    return (
      <div className={STANDALONE}>
        <Alert variant="destructive">
          <AlertDescription>This interview could not be loaded.</AlertDescription>
        </Alert>
        <Link
          href="/dashboard"
          className="text-body-sm text-primary underline-offset-4 hover:underline"
        >
          Back to dashboard
        </Link>
      </div>
    );
  }

  const status = detail.data.status;
  if (status === "created" || status === "active") {
    return <LiveRoom {...props} iceServers={recallIceServers(sessionId)} />;
  }
  if (status === "interrupted") return <ResumeGate {...props} />;

  return (
    <div className={STANDALONE}>
      <Alert>
        <AlertDescription>
          This interview has ended. <Link href={`/reports/${sessionId}`}>View your report</Link>
        </AlertDescription>
      </Alert>
    </div>
  );
}

function ResumeGate(props: InterviewRoomProps) {
  const { sessionId } = props;
  const resume = useInterviewResumeSession();
  const end = useInterviewEndSession();
  const router = useRouter();
  const [iceServers, setIceServers] = useState<IceServer[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (iceServers) return <LiveRoom {...props} iceServers={iceServers} />;

  const busy = resume.isPending || end.isPending;

  return (
    <div className={STANDALONE}>
      <h1 className="text-subhead font-semibold text-ink">This interview was interrupted</h1>
      <p className="text-ink-muted">
        You can pick up from the last checkpoint or end now and generate your report.
      </p>
      <div className="flex gap-sm">
        <Button
          type="button"
          disabled={busy}
          onClick={() =>
            resume.mutate(
              { path: { session_id: sessionId } },
              {
                onSuccess: (data) => {
                  rememberIceServers(sessionId, data.ice_servers);
                  setIceServers(data.ice_servers);
                },
                onError: (err) => setError(describeSessionError(err)),
              },
            )
          }
        >
          Resume
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={busy}
          onClick={() =>
            end.mutate(
              { path: { session_id: sessionId } },
              {
                onSuccess: () => router.push(`/reports/${sessionId}`),
                onError: (err) => setError(describeSessionError(err)),
              },
            )
          }
        >
          End and generate report
        </Button>
      </div>
      {error ? (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      ) : null}
    </div>
  );
}

type LiveRoomProps = InterviewRoomProps & { iceServers: IceServer[] };

function LiveRoom({ sessionId, scene, sidebar, codePanel, sceneReady, iceServers }: LiveRoomProps) {
  return (
    <VoiceProvider sessionId={sessionId} iceServers={iceServers} sceneReady={sceneReady}>
      <RoomChrome sessionId={sessionId} scene={scene} sidebar={sidebar} codePanel={codePanel} />
    </VoiceProvider>
  );
}

type RoomChromeProps = Pick<InterviewRoomProps, "sessionId" | "scene" | "sidebar" | "codePanel">;

function RoomChrome({ sessionId, scene, sidebar, codePanel }: RoomChromeProps) {
  const router = useRouter();
  const actions = useVoiceActions();
  const editorOpen = useEditorStore((s) => s.open);
  const editorProblemId = useEditorStore((s) => s.problemId);
  const openProblem = useEditorStore((s) => s.openProblem);
  const banners = useNoticeStore((s) => s.banners);
  const endSession = useInterviewEndSession({
    mutation: {
      onSuccess: () => {
        router.push(`/reports/${sessionId}`);
      },
    },
  });
  const [endError, setEndError] = useState<string | null>(null);

  useEffect(() => () => resetSessionStores(), []);

  function onEnd() {
    setEndError(null);
    actions.endSession();
    endSession.mutate(
      { path: { session_id: sessionId } },
      { onError: (err) => setEndError(describeSessionError(err)) },
    );
  }

  return (
    <div className="flex h-dvh flex-col bg-canvas text-ink">
      <header className="flex items-center justify-between gap-md border-b border-hairline p-md">
        <PhaseLabel />
        <EndingNotice />
      </header>

      <div className="flex min-h-0 flex-1">
        {editorOpen && codePanel ? (
          <aside className="flex w-[40%] min-w-0 flex-col border-r border-hairline bg-surface-1 animate-in slide-in-from-left motion-reduce:animate-none">
            {codePanel}
          </aside>
        ) : null}
        <main className="relative min-w-0 flex-1">{scene}</main>
        {sidebar ? (
          <aside className="w-80 shrink-0 overflow-y-auto border-l border-hairline p-md">
            {sidebar}
          </aside>
        ) : null}
      </div>

      <footer className="flex flex-col gap-sm border-t border-hairline bg-surface-1 p-md">
        {Object.values(banners).map((notice) =>
          notice ? (
            <Alert key={notice.id} variant={notice.level === "error" ? "destructive" : "default"}>
              <AlertDescription>{notice.message}</AlertDescription>
            </Alert>
          ) : null,
        )}
        <Captions />
        <div className="flex flex-wrap items-center gap-sm">
          <span className="text-body-sm text-ink-muted" aria-live="polite">
            {actions.isMicEnabled ? "Microphone on" : "Microphone muted"}
          </span>
          <Button
            type="button"
            variant="outline"
            onClick={() => actions.setMicEnabled(!actions.isMicEnabled)}
          >
            {actions.isMicEnabled ? "Mute microphone" : "Unmute microphone"}
          </Button>
          <Button type="button" variant="outline" onClick={() => actions.requestRepeat()}>
            Repeat question
          </Button>
          {codePanel && !editorOpen && editorProblemId ? (
            <Button type="button" variant="outline" onClick={() => openProblem(editorProblemId)}>
              Open code editor
            </Button>
          ) : null}
          <Button
            type="button"
            variant="destructive"
            onClick={onEnd}
            disabled={endSession.isPending}
          >
            End interview
          </Button>
        </div>
        {endError ? (
          <Alert variant="destructive">
            <AlertDescription>{endError}</AlertDescription>
          </Alert>
        ) : null}
      </footer>
    </div>
  );
}

function PhaseLabel() {
  const phase = useRoomStore((s) => s.phase);
  const endsAt = useRoomStore((s) => s.phaseEndsAt);
  return (
    <div className="flex items-baseline gap-md">
      <span className="font-semibold text-ink">{phase ? PHASE_LABELS[phase] : "Connecting…"}</span>
      {endsAt !== null ? <PhaseCountdown endsAt={endsAt} /> : null}
    </div>
  );
}

function PhaseCountdown({ endsAt }: { endsAt: number }) {
  const now = useNow();
  const seconds = Math.max(0, Math.ceil((endsAt - now) / 1000));
  const mm = String(Math.floor(seconds / 60)).padStart(2, "0");
  const ss = String(seconds % 60).padStart(2, "0");
  return (
    <time className="font-mono text-mono text-ink-muted" dateTime={`PT${seconds}S`}>
      {mm}:{ss} left
    </time>
  );
}

function EndingNotice() {
  const ending = useRoomStore((s) => s.ending);
  const now = useNow();
  if (!ending) return null;
  const seconds = Math.max(0, Math.ceil((ending.at - now) / 1000));
  return <output className="block text-body-sm text-warning">Session ends in {seconds}s</output>;
}

/** Wall-clock tick for countdowns; once per second, never per frame. */
function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}
