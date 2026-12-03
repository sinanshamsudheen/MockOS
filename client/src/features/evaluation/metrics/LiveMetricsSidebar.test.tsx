import { act, screen, within } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { beforeAll, beforeEach, describe, expect, it } from "vitest";
import { useMetricsStore } from "@/stores";
import { renderWithQuery } from "@/test/render";
import { LiveMetricsSidebar } from "./LiveMetricsSidebar";

beforeAll(() => {
  // Recharts' ResponsiveContainer needs ResizeObserver, which jsdom does not provide.
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

beforeEach(() => {
  act(() => useMetricsStore.getState().reset());
});

describe("LiveMetricsSidebar", () => {
  it("FR-UI-6: shows a waiting state before the first answer is scored", () => {
    renderWithQuery(<LiveMetricsSidebar />);
    expect(screen.getByText("Waiting for first answer…")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Waiting for first answer");
  });

  it("FR-UI-6: renders the store values as labelled gauges and updates them live", () => {
    renderWithQuery(<LiveMetricsSidebar />);
    act(() =>
      useMetricsStore
        .getState()
        .push({ confidence: 0.71, clarity: 0.5, technicalAccuracy: 0.8, tsMs: 1 }),
    );

    const confidence = screen.getByRole("group", { name: "Confidence, 71%" });
    expect(within(confidence).getByText("71%")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Clarity, 50%" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Technical accuracy, 80%" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Confidence 71%. Clarity 50%");

    act(() =>
      useMetricsStore
        .getState()
        .push({ confidence: 0.4, clarity: 0.5, technicalAccuracy: 0.8, tsMs: 2 }),
    );
    expect(screen.getByRole("group", { name: "Confidence, 40%" })).toBeInTheDocument();
  });

  it("FR-UI-6: collapses without losing the live summary for screen readers", async () => {
    const user = userEvent.setup();
    renderWithQuery(<LiveMetricsSidebar />);
    act(() =>
      useMetricsStore
        .getState()
        .push({ confidence: 0.6, clarity: 0.6, technicalAccuracy: 0.6, tsMs: 1 }),
    );

    await user.click(screen.getByRole("button", { name: "Hide" }));
    expect(screen.queryByRole("group", { name: /Confidence/ })).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Confidence 60%");
  });
});
