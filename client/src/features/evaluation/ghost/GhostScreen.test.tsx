import { screen } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";
import {
  evaluationGetGhostHandler,
  evaluationGetGhostHandlerResponse404,
  evaluationGetReportHandler,
  evaluationGetReportHandlerResponse200,
} from "@/gen/api/handlers";
import { env } from "@/lib/env";
import { MOCK_SESSION_ID } from "@/mocks/fixtures";
import { server } from "@/mocks/node";
import { MOCK_REPORT } from "@/mocks/scenarios/evaluation";
import { renderWithQuery } from "@/test/render";
import { GhostScreen } from "./GhostScreen";

beforeAll(() => {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  Element.prototype.scrollIntoView = () => {};
});

describe("GhostScreen", () => {
  it("FR-GHOST-1: fetches the ghost payload and renders the timeline", async () => {
    renderWithQuery(<GhostScreen sessionId={MOCK_SESSION_ID} />);
    expect(screen.getByRole("heading", { name: "Ghost Mode" })).toBeInTheDocument();
    expect(await screen.findByTestId("ghost-timeline")).toBeInTheDocument();
    expect(screen.getAllByTestId("thought-bubble").length).toBeGreaterThan(0);
  });

  it("shows an unavailable state when the ghost data is missing", async () => {
    server.use(
      evaluationGetGhostHandler(
        () => evaluationGetGhostHandlerResponse404({ title: "Not found" }),
        {
          baseURL: env.NEXT_PUBLIC_API_BASE_URL,
        },
      ),
    );
    renderWithQuery(<GhostScreen sessionId={MOCK_SESSION_ID} />);
    expect(await screen.findByText("Ghost Mode is unavailable")).toBeInTheDocument();
  });

  it("waits for a generating report before requesting Ghost Mode", async () => {
    let reportCalls = 0;
    let ghostCalls = 0;
    server.use(
      evaluationGetReportHandler(
        () => {
          reportCalls += 1;
          return evaluationGetReportHandlerResponse200(
            reportCalls === 1 ? { session_id: MOCK_SESSION_ID, status: "running" } : MOCK_REPORT,
          );
        },
        { baseURL: env.NEXT_PUBLIC_API_BASE_URL },
      ),
      evaluationGetGhostHandler(
        () => {
          ghostCalls += 1;
          return evaluationGetGhostHandlerResponse404({ title: "Not found" });
        },
        { baseURL: env.NEXT_PUBLIC_API_BASE_URL },
      ),
    );
    renderWithQuery(<GhostScreen sessionId={MOCK_SESSION_ID} />);
    expect(
      await screen.findByText("Ghost Mode opens when the report is ready."),
    ).toBeInTheDocument();
    expect(ghostCalls).toBe(0);
    expect(
      await screen.findByText("Ghost Mode is unavailable", undefined, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(ghostCalls).toBeGreaterThan(0);
  });
});
