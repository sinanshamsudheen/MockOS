import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeTransport } from "@/features/voice";
import {
  interviewEndSessionHandler,
  interviewEndSessionHandlerResponse200,
} from "@/gen/api/handlers/interviewEndSessionHandler";
import { interviewGetSessionHandler } from "@/gen/api/handlers/interviewGetSessionHandler";
import { createSessionDetail } from "@/gen/api/mocks/createSessionDetail";
import { env } from "@/lib/env";
import { MOCK_SESSION_ID } from "@/mocks/fixtures";
import { server } from "@/mocks/node";
import { resetSessionStores, useEditorStore, useNoticeStore } from "@/stores";
import { renderWithQuery } from "@/test/render";
import { InterviewRoom } from "./InterviewRoom";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

// The room uses the scripted transport here, so no WebRTC is attempted in jsdom.
vi.mock("@/lib/env", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/env")>();
  return { env: { ...actual.env, NEXT_PUBLIC_VOICE_TRANSPORT: "fake" } };
});

const baseURL = env.NEXT_PUBLIC_API_BASE_URL;

function renderRoom() {
  return renderWithQuery(
    <InterviewRoom
      sessionId={MOCK_SESSION_ID}
      scene={<div>scene</div>}
      sidebar={<div>metrics</div>}
    />,
  );
}

describe("InterviewRoom", () => {
  beforeEach(() => {
    push.mockClear();
    resetSessionStores();
  });

  it("FR-VOICE-7: renders the captions container and the room controls", async () => {
    renderRoom();
    expect(await screen.findByTestId("captions")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "End interview" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Repeat question" })).toBeInTheDocument();
    expect(screen.getByText("scene")).toBeInTheDocument();
    expect(screen.getByText("metrics")).toBeInTheDocument();
  });

  it("reopens a closed code panel while its problem is still current", async () => {
    renderWithQuery(
      <InterviewRoom
        sessionId={MOCK_SESSION_ID}
        scene={<div>scene</div>}
        codePanel={<div>code panel</div>}
      />,
    );
    await screen.findByTestId("captions");
    act(() => useEditorStore.getState().openProblem("two-sum"));
    expect(screen.getByText("code panel")).toBeInTheDocument();

    act(() => useEditorStore.getState().close());
    expect(screen.queryByText("code panel")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Open code editor" }));
    expect(screen.getByText("code panel")).toBeInTheDocument();
  });

  it("FR-UI-7: shows a persistent degraded-mode banner until it is cleared", async () => {
    renderRoom();
    await screen.findByTestId("captions");
    act(() => {
      useNoticeStore.getState().push({
        type: "session.notice",
        level: "warning",
        code: "tts_fallback",
        message: "Using system voice — reduced quality",
      });
    });
    expect(await screen.findByText("Using system voice — reduced quality")).toBeInTheDocument();
    act(() => useNoticeStore.getState().clearBanner("tts_fallback"));
    await waitFor(() =>
      expect(screen.queryByText("Using system voice — reduced quality")).not.toBeInTheDocument(),
    );
  });

  it("End flow: sends candidate.end_session, posts /end and navigates to the report", async () => {
    const sent = vi.spyOn(FakeTransport.prototype, "sendMessage");
    const ended = vi.fn();
    server.use(
      interviewEndSessionHandler(
        () => {
          ended();
          return interviewEndSessionHandlerResponse200(createSessionDetail({ status: "ended" }));
        },
        { baseURL },
      ),
    );
    renderRoom();
    await screen.findByTestId("captions");

    fireEvent.click(screen.getByRole("button", { name: "End interview" }));

    await waitFor(() => expect(push).toHaveBeenCalledWith(`/reports/${MOCK_SESSION_ID}`));
    expect(ended).toHaveBeenCalledTimes(1);
    expect(
      sent.mock.calls.some(
        (call) => (call[0].data as { t?: string }).t === "candidate.end_session",
      ),
    ).toBe(true);
    sent.mockRestore();
  });

  it("Resume gate: an interrupted session offers end-and-report without joining the voice room", async () => {
    server.use(
      interviewGetSessionHandler(
        createSessionDetail({ id: MOCK_SESSION_ID, status: "interrupted", can_resume: true }),
        { baseURL },
      ),
    );
    renderRoom();
    expect(await screen.findByText("This interview was interrupted")).toBeInTheDocument();
    expect(screen.queryByTestId("captions")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "End and generate report" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith(`/reports/${MOCK_SESSION_ID}`));
  });

  it("does not mount the transport for an ended session", async () => {
    const connect = vi.spyOn(FakeTransport.prototype, "_connect");
    server.use(
      interviewGetSessionHandler(createSessionDetail({ id: MOCK_SESSION_ID, status: "ended" }), {
        baseURL,
      }),
    );
    renderRoom();
    expect(await screen.findByText("This interview has ended.")).toBeInTheDocument();
    expect(connect).not.toHaveBeenCalled();
    connect.mockRestore();
  });
});
