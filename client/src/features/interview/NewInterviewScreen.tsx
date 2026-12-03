"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { MicCheck } from "@/features/voice";
import {
  type BranchKey,
  type CreateSessionRequest,
  type FocusTopicKey,
  type InterviewModeKey,
  type ModeInfo,
  useIdentityGetMe,
  useInterviewCreateSession,
  useInterviewListModes,
} from "@/lib/api";
import { describeSessionError } from "./errors";
import { rememberIceServers } from "./iceStorage";

const FOCUS_LABELS: Record<FocusTopicKey, string> = {
  dsa: "DSA",
  hr: "HR",
  system_design: "System Design",
};
const BRANCH_LABELS: Record<BranchKey, string> = {
  cs: "Computer Science",
  ece: "Electronics (ECE)",
  mech: "Mechanical",
  other: "Other",
};

type Step = "mode" | "mic";

export type SessionChoice = {
  mode: InterviewModeKey;
  focusTopic: FocusTopicKey;
  companySlug: string;
  branch: BranchKey;
};

/** Body for POST /sessions. Non-Branch modes use the candidate's profile branch (FR-MODE-4). */
export function buildCreateSessionBody(
  choice: SessionChoice,
  profileBranch: BranchKey,
): CreateSessionRequest {
  return {
    mode: choice.mode,
    branch: choice.mode === "branch" ? choice.branch : profileBranch,
    company_slug: choice.mode === "company" ? choice.companySlug : null,
    focus_topic: choice.mode === "focus" ? choice.focusTopic : null,
  };
}

/** Mode picker → mic check → POST /sessions → /interview/{id} (FR-MODE-1..5, FR-VOICE-1). */
export function NewInterviewScreen() {
  const router = useRouter();
  const modes = useInterviewListModes();
  const me = useIdentityGetMe();
  const create = useInterviewCreateSession();

  const [step, setStep] = useState<Step>("mode");
  const [mode, setMode] = useState<InterviewModeKey>("full_panel");
  const [focusTopic, setFocusTopic] = useState<FocusTopicKey>("dsa");
  const [companySlug, setCompanySlug] = useState("");
  const [branch, setBranch] = useState<BranchKey>("cs");
  const [error, setError] = useState<string | null>(null);

  if (modes.isPending) return <p className="text-ink-muted">Loading interview modes…</p>;
  if (modes.isError || !modes.data) {
    return (
      <Alert variant="destructive">
        <AlertDescription>
          Interview modes could not be loaded. Refresh to try again.
        </AlertDescription>
      </Alert>
    );
  }

  const catalogue = modes.data;
  const selected: ModeInfo | undefined = catalogue.modes.find((m) => m.mode === mode);
  const needsCompany = mode === "company";
  const canContinue = !!selected && (!needsCompany || companySlug !== "") && !me.isPending;

  function startInterview() {
    const profileBranch: BranchKey = me.data?.profile?.branch ?? "other";
    const body = buildCreateSessionBody({ mode, focusTopic, companySlug, branch }, profileBranch);
    setError(null);
    create.mutate(
      { body },
      {
        onSuccess: (session) => {
          rememberIceServers(session.session_id, session.ice_servers);
          router.push(`/interview/${session.session_id}`);
        },
        onError: (err) => setError(describeSessionError(err)),
      },
    );
  }

  if (step === "mic") {
    return (
      <div className="flex flex-col gap-lg">
        <MicCheck onContinue={startInterview} />
        {create.isPending ? (
          <p className="text-body-sm text-ink-muted">Starting your interview…</p>
        ) : null}
        {error ? (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        ) : null}
        <Button
          type="button"
          variant="outline"
          onClick={() => setStep("mode")}
          disabled={create.isPending}
        >
          Back
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-lg">
      <h1 className="text-subhead font-semibold text-ink">Choose your interview</h1>
      <RadioGroup
        aria-label="Interview mode"
        value={mode}
        onValueChange={(value) => setMode(value as InterviewModeKey)}
        className="gap-md"
      >
        {catalogue.modes.map((m) => (
          <Label
            key={m.mode}
            className="flex cursor-pointer items-start gap-md rounded-lg border border-hairline bg-surface-1 p-lg"
          >
            <RadioGroupItem value={m.mode} aria-label={m.label} className="mt-xs" />
            <Card className="flex-1 border-0 bg-transparent shadow-none">
              <CardHeader className="p-0">
                <CardTitle className="text-body">{m.label}</CardTitle>
                <CardDescription>{describeMode(m)}</CardDescription>
              </CardHeader>
            </Card>
          </Label>
        ))}
      </RadioGroup>

      {mode === "focus" && selected?.focus_topics ? (
        <fieldset className="flex flex-col gap-sm">
          <legend className="text-body-sm font-medium text-ink">Topic</legend>
          <RadioGroup
            aria-label="Focus topic"
            value={focusTopic}
            onValueChange={(value) => setFocusTopic(value as FocusTopicKey)}
          >
            {selected.focus_topics.map((topic) => (
              <Label key={topic} className="flex items-center gap-sm text-ink">
                <RadioGroupItem value={topic} aria-label={FOCUS_LABELS[topic]} />
                {FOCUS_LABELS[topic]}
              </Label>
            ))}
          </RadioGroup>
        </fieldset>
      ) : null}

      {mode === "company" ? (
        <div className="flex flex-col gap-sm">
          <Label htmlFor="company-select">Target company</Label>
          <select
            id="company-select"
            value={companySlug}
            onChange={(e) => setCompanySlug(e.target.value)}
            className="rounded-lg border border-hairline bg-surface-1 p-sm text-ink"
          >
            <option value="">Select a company</option>
            {catalogue.companies.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
      ) : null}

      {mode === "branch" ? (
        <fieldset className="flex flex-col gap-sm">
          <legend className="text-body-sm font-medium text-ink">Branch</legend>
          <RadioGroup
            aria-label="Branch"
            value={branch}
            onValueChange={(value) => setBranch(value as BranchKey)}
          >
            {catalogue.branches.map((b) => (
              <Label key={b} className="flex items-center gap-sm text-ink">
                <RadioGroupItem value={b} aria-label={BRANCH_LABELS[b]} />
                {BRANCH_LABELS[b]}
              </Label>
            ))}
          </RadioGroup>
        </fieldset>
      ) : null}

      <Button type="button" onClick={() => setStep("mic")} disabled={!canContinue}>
        Continue to mic check
      </Button>
    </div>
  );
}

function describeMode(m: ModeInfo): string {
  const agents = m.agents.length;
  return `${m.min_minutes}–${m.max_minutes} min · ${agents} ${agents === 1 ? "agent" : "agents"}`;
}
