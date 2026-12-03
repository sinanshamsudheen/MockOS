import { screen } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";
import {
  evaluationGetGhostHandler,
  evaluationGetGhostHandlerResponse404,
} from "@/gen/api/handlers";
import { env } from "@/lib/env";
import { MOCK_SESSION_ID } from "@/mocks/fixtures";
import { server } from "@/mocks/node";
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
});
