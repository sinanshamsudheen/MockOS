import { render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";
import {
  evaluationGetSharedReportHandler,
  evaluationGetSharedReportHandlerResponse404,
  evaluationGetSharedReportHandlerResponse429,
} from "@/gen/api/handlers";
import { env } from "@/lib/env";
import { MOCK_SHARE_TOKEN } from "@/mocks/fixtures";
import { server } from "@/mocks/node";
import { loadSharedReport } from "./loadSharedReport";
import { SharedReportView } from "./SharedReportView";

const baseURL = env.NEXT_PUBLIC_API_BASE_URL;

beforeAll(() => {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

describe("server-rendered share page", () => {
  it("FR-XRAY-6: loads the public report server-side and renders it without share controls", async () => {
    const result = await loadSharedReport(MOCK_SHARE_TOKEN);
    expect(result.kind).toBe("ready");
    render(<SharedReportView result={result} />);
    expect(screen.getByTestId("xray-report")).toBeInTheDocument();
    expect(screen.getByText(/Asha/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /share|revoke/i })).not.toBeInTheDocument();
  });

  it("FR-XRAY-6: a revoked link and rate limiting map to safe messages", async () => {
    server.use(
      evaluationGetSharedReportHandler(
        () => evaluationGetSharedReportHandlerResponse404({ title: "Not found" }),
        { baseURL },
      ),
    );
    await expect(loadSharedReport("revoked")).resolves.toEqual({ kind: "invalid" });
    server.use(
      evaluationGetSharedReportHandler(
        () => evaluationGetSharedReportHandlerResponse429({ title: "Slow down" }),
        { baseURL },
      ),
    );
    await expect(loadSharedReport("busy")).resolves.toEqual({ kind: "rate_limited" });
  });
});
