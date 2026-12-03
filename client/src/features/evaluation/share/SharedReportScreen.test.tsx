import { screen } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";
import {
  evaluationGetSharedReportHandler,
  evaluationGetSharedReportHandlerResponse404,
} from "@/gen/api/handlers";
import { env } from "@/lib/env";
import { MOCK_SHARE_TOKEN } from "@/mocks/fixtures";
import { server } from "@/mocks/node";
import { renderWithQuery } from "@/test/render";
import { SharedReportScreen } from "./SharedReportScreen";

beforeAll(() => {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

describe("SharedReportScreen", () => {
  it("FR-XRAY-6: renders the public report with the candidate's first name only", async () => {
    renderWithQuery(<SharedReportScreen token={MOCK_SHARE_TOKEN} />);
    expect(await screen.findByTestId("xray-report")).toBeInTheDocument();
    expect(screen.getByText(/Asha/)).toBeInTheDocument();
  });

  it("FR-XRAY-6: hides share controls and the Ghost Mode link on the public page", async () => {
    renderWithQuery(<SharedReportScreen token={MOCK_SHARE_TOKEN} />);
    await screen.findByTestId("xray-report");
    expect(screen.queryByRole("button", { name: /share|revoke|show/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /ghost/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("FR-XRAY-6: a revoked or unknown link shows an invalid-link message", async () => {
    server.use(
      evaluationGetSharedReportHandler(
        () => evaluationGetSharedReportHandlerResponse404({ title: "Not found" }),
        {
          baseURL: env.NEXT_PUBLIC_API_BASE_URL,
        },
      ),
    );
    renderWithQuery(<SharedReportScreen token="revoked" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("invalid or has been revoked");
  });
});
