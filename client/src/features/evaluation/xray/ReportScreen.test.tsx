import { screen, waitFor } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import {
  evaluationCreateShareHandler,
  evaluationGetReportHandler,
  evaluationGetReportHandlerResponse200,
} from "@/gen/api/handlers";
import { env } from "@/lib/env";
import { MOCK_SESSION_ID } from "@/mocks/fixtures";
import { server } from "@/mocks/node";
import { MOCK_REPORT, MOCK_SHARE_URL } from "@/mocks/scenarios/evaluation";
import { renderWithQuery } from "@/test/render";
import { ReportScreen } from "./ReportScreen";

const baseURL = env.NEXT_PUBLIC_API_BASE_URL;

beforeAll(() => {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

afterEach(() => {
  server.events.removeAllListeners();
});

describe("ReportScreen", () => {
  it("FR-XRAY-5: shows progress while generating, then polls until ready", async () => {
    let calls = 0;
    server.use(
      evaluationGetReportHandler(
        () => {
          calls += 1;
          return evaluationGetReportHandlerResponse200(
            calls === 1 ? { session_id: MOCK_SESSION_ID, status: "pending" } : MOCK_REPORT,
          );
        },
        { baseURL },
      ),
    );

    renderWithQuery(<ReportScreen sessionId={MOCK_SESSION_ID} />);
    expect(await screen.findByText(/Your report is queued/)).toBeInTheDocument();

    expect(
      await screen.findByTestId("xray-report", undefined, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(calls).toBeGreaterThanOrEqual(2);
  });

  it("FR-XRAY-5: stops polling and shows a failure state when generation fails", async () => {
    server.use(
      evaluationGetReportHandler({ session_id: MOCK_SESSION_ID, status: "failed" }, { baseURL }),
    );
    renderWithQuery(<ReportScreen sessionId={MOCK_SESSION_ID} />);
    expect(await screen.findByText("Report generation failed")).toBeInTheDocument();
    expect(screen.queryByTestId("xray-report")).not.toBeInTheDocument();
  });

  it("FR-XRAY-6: creates a share link and revokes it through the share endpoints", async () => {
    const user = userEvent.setup();
    const requests: string[] = [];
    server.events.on("request:start", ({ request }) => {
      requests.push(`${request.method} ${new URL(request.url).pathname}`);
    });

    renderWithQuery(<ReportScreen sessionId={MOCK_SESSION_ID} />);
    await user.click(await screen.findByRole("button", { name: "Create share link" }));

    expect(await screen.findByRole("textbox", { name: "Share link" })).toHaveValue(MOCK_SHARE_URL);
    await user.click(screen.getByRole("button", { name: "Revoke link" }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Create share link" })).toBeInTheDocument(),
    );

    expect(requests).toContain(`POST /api/v1/reports/${MOCK_SESSION_ID}/share`);
    expect(requests).toContain(`DELETE /api/v1/reports/${MOCK_SESSION_ID}/share`);
  });

  it("FR-XRAY-6: reports a failed share call without losing the report", async () => {
    const user = userEvent.setup();
    server.use(
      evaluationCreateShareHandler(
        () => new Response(JSON.stringify({ title: "Conflict" }), { status: 409 }),
        { baseURL },
      ),
    );
    renderWithQuery(<ReportScreen sessionId={MOCK_SESSION_ID} />);
    await user.click(await screen.findByRole("button", { name: "Create share link" }));
    expect(await screen.findByText("Conflict")).toBeInTheDocument();
    expect(screen.getByTestId("xray-report")).toBeInTheDocument();
  });

  it("links to Ghost Mode for the same session", async () => {
    renderWithQuery(<ReportScreen sessionId={MOCK_SESSION_ID} />);
    const link = await screen.findByRole("link", { name: "Open Ghost Mode" });
    expect(link).toHaveAttribute("href", `/reports/${MOCK_SESSION_ID}/ghost`);
  });
});
