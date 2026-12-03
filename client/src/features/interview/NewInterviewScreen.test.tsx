import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { identityGetMeHandler } from "@/gen/api/handlers/identityGetMeHandler";
import {
  interviewCreateSessionHandler,
  interviewCreateSessionHandlerResponse201,
  interviewCreateSessionHandlerResponse503,
} from "@/gen/api/handlers/interviewCreateSessionHandler";
import { createMeResponse } from "@/gen/api/mocks/createMeResponse";
import { createProfile } from "@/gen/api/mocks/createProfile";
import type { CreateSessionRequest } from "@/gen/api/types/CreateSessionRequest";
import type { Problem } from "@/gen/api/types/Problem";
import { env } from "@/lib/env";
import { MOCK_SESSION_ID } from "@/mocks/fixtures";
import { server } from "@/mocks/node";
import { renderWithQuery } from "@/test/render";
import { buildCreateSessionBody, NewInterviewScreen } from "./NewInterviewScreen";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const baseURL = env.NEXT_PUBLIC_API_BASE_URL;

function problem(code: string, status: number, extra: Partial<Problem> = {}): Problem {
  return { type: `https://mockos.dev/errors/${code}`, title: code, status, code, ...extra };
}

/** Captures POST /sessions bodies and answers with a fixed session. */
function captureCreate(bodies: CreateSessionRequest[]) {
  server.use(
    interviewCreateSessionHandler(
      async ({ request }) => {
        bodies.push((await request.json()) as CreateSessionRequest);
        return interviewCreateSessionHandlerResponse201({
          session_id: MOCK_SESSION_ID,
          ice_servers: [{ urls: ["stun:turn.test:3478"] }],
          expires_at: "2030-01-01T00:00:00Z",
        });
      },
      { baseURL },
    ),
  );
}

function withProfileBranch(branch: "cs" | "ece" | "mech") {
  server.use(
    identityGetMeHandler(createMeResponse({ profile: createProfile({ branch }) }), { baseURL }),
  );
}

async function renderScreen() {
  renderWithQuery(<NewInterviewScreen />);
  await screen.findByRole("radiogroup", { name: "Interview mode" });
}

/** Chooses a mode radio, then walks to the mic step. */
async function goToMicStep(modeLabel: string) {
  fireEvent.click(screen.getByRole("radio", { name: modeLabel }));
}

async function continueToMic() {
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Continue to mic check" })).toBeEnabled(),
  );
  fireEvent.click(screen.getByRole("button", { name: "Continue to mic check" }));
}

describe("NewInterviewScreen", () => {
  beforeEach(() => {
    push.mockClear();
    withProfileBranch("cs");
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia: vi.fn() },
      configurable: true,
    });
  });

  it("FR-MODE-1..5: lists all five modes with durations and agents", async () => {
    await renderScreen();
    const group = screen.getByRole("radiogroup", { name: "Interview mode" });
    for (const label of ["Full Panel", "Focus", "Company", "Branch", "Blitz"]) {
      expect(within(group).getByRole("radio", { name: label })).toBeInTheDocument();
    }
    expect(within(group).getByText("45–60 min · 3 agents")).toBeInTheDocument();
    expect(within(group).getByText("20–20 min · 2 agents")).toBeInTheDocument();
  });

  it("FR-MODE-2: Focus posts mode focus with the chosen topic and profile branch", async () => {
    const bodies: CreateSessionRequest[] = [];
    captureCreate(bodies);
    await renderScreen();
    await goToMicStep("Focus");
    fireEvent.click(screen.getByRole("radio", { name: "System Design" }));
    await continueToMic();
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith(`/interview/${MOCK_SESSION_ID}`));
    expect(bodies).toEqual([
      { mode: "focus", branch: "cs", company_slug: null, focus_topic: "system_design" },
    ]);
  });

  it("FR-MODE-3: Company needs a company before continuing and posts its slug", async () => {
    const bodies: CreateSessionRequest[] = [];
    captureCreate(bodies);
    await renderScreen();
    await goToMicStep("Company");
    expect(screen.getByRole("button", { name: "Continue to mic check" })).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Target company"), { target: { value: "acme" } });
    await continueToMic();
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));

    await waitFor(() => expect(push).toHaveBeenCalled());
    expect(bodies[0]).toMatchObject({ mode: "company", company_slug: "acme", focus_topic: null });
  });

  it("FR-MODE-4: Branch posts the picked branch, not the profile branch", async () => {
    const bodies: CreateSessionRequest[] = [];
    captureCreate(bodies);
    await renderScreen();
    await goToMicStep("Branch");
    fireEvent.click(screen.getByRole("radio", { name: "Electronics (ECE)" }));
    await continueToMic();
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));

    await waitFor(() => expect(push).toHaveBeenCalled());
    expect(bodies[0]).toMatchObject({ mode: "branch", branch: "ece" });
  });

  it("FR-MODE-5: Blitz posts mode blitz with the profile branch", async () => {
    const bodies: CreateSessionRequest[] = [];
    captureCreate(bodies);
    withProfileBranch("mech");
    await renderScreen();
    await goToMicStep("Blitz");
    await continueToMic();
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));

    await waitFor(() => expect(push).toHaveBeenCalled());
    expect(bodies[0]).toMatchObject({ mode: "blitz", branch: "mech" });
  });

  it("FR-MODE-1: Full Panel uses the default selection", async () => {
    const bodies: CreateSessionRequest[] = [];
    captureCreate(bodies);
    await renderScreen();
    await continueToMic();
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
    await waitFor(() => expect(push).toHaveBeenCalled());
    expect(bodies[0]).toMatchObject({ mode: "full_panel", focus_topic: null });
  });

  it.each([
    [
      "capacity_full",
      () =>
        interviewCreateSessionHandlerResponse503(
          problem("capacity_full", 503, { retry_after_s: 42 }),
        ),
      /Try again in 42 seconds/,
    ],
    [
      "session_already_active",
      () =>
        new HttpResponse(JSON.stringify(problem("session_already_active", 409)), {
          status: 409,
          headers: { "Content-Type": "application/problem+json" },
        }),
      /already have an interview in progress/,
    ],
    [
      "access_expired",
      () =>
        new HttpResponse(JSON.stringify(problem("access_expired", 403)), {
          status: 403,
          headers: { "Content-Type": "application/problem+json" },
        }),
      /access window has ended/,
    ],
    [
      "daily_limit_reached",
      () =>
        new HttpResponse(JSON.stringify(problem("daily_limit_reached", 429)), {
          status: 429,
          headers: { "Content-Type": "application/problem+json" },
        }),
      /today's interview limit/,
    ],
  ])("FR-MODE-1..5 error handling: %s shows a clear message and does not navigate", async (_code, respond, message) => {
    server.use(interviewCreateSessionHandler(() => respond(), { baseURL }));
    await renderScreen();
    await continueToMic();
    fireEvent.click(await screen.findByRole("button", { name: "Continue" }));
    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });

  it("builds the body per mode", () => {
    const base = {
      mode: "full_panel",
      focusTopic: "dsa",
      companySlug: "",
      branch: "mech",
    } as const;
    expect(buildCreateSessionBody({ ...base, mode: "branch" }, "cs")).toEqual({
      mode: "branch",
      branch: "mech",
      company_slug: null,
      focus_topic: null,
    });
    expect(buildCreateSessionBody({ ...base }, "cs").branch).toBe("cs");
  });
});
