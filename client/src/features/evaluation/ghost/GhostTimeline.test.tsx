import { render, screen, within } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { MOCK_MOMENT_OF_LOSS, MOCK_THOUGHT_EVENTS, MOCK_TURNS } from "@/mocks/scenarios/evaluation";
import { GhostTimeline } from "./GhostTimeline";

const scrollIntoView = vi.fn();

beforeAll(() => {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
  Element.prototype.scrollIntoView = scrollIntoView;
});

beforeEach(() => {
  scrollIntoView.mockClear();
});

function renderTimeline() {
  return render(
    <GhostTimeline
      transcript={MOCK_TURNS}
      thoughtEvents={MOCK_THOUGHT_EVENTS}
      momentOfLossTMs={MOCK_MOMENT_OF_LOSS.t_ms}
    />,
  );
}

describe("GhostTimeline", () => {
  it("FR-GHOST-1: renders the transcript in order with a lane per agent plus the evaluator", () => {
    const { container } = renderTimeline();
    const seqs = Array.from(container.querySelectorAll("li[data-seq]")).map((li) =>
      Number((li as HTMLElement).dataset.seq),
    );
    expect(seqs).toEqual(MOCK_TURNS.map((t) => t.seq));
    for (const lane of ["Technical lead", "HR manager", "Stress tester", "Evaluator"]) {
      expect(screen.getAllByText(lane).length).toBeGreaterThan(0);
    }
  });

  it("FR-GHOST-1: anchors every bubble at its t_ms beside the turn it belongs to", () => {
    const { container } = renderTimeline();
    const sorted = [...MOCK_TURNS].sort((a, b) => a.start_ms - b.start_ms);
    const bubbles = Array.from(
      container.querySelectorAll<HTMLElement>("[data-testid='thought-bubble']"),
    );
    expect(bubbles).toHaveLength(MOCK_THOUGHT_EVENTS.length);

    for (const bubble of bubbles) {
      const row = bubble.closest<HTMLElement>("li[data-seq]");
      const seq = Number(row?.dataset.seq);
      const t = Number(bubble.dataset.tMs);
      const index = sorted.findIndex((turn) => turn.seq === seq);
      const turn = sorted[index];
      expect(turn).toBeDefined();
      expect(turn?.start_ms ?? Infinity).toBeLessThanOrEqual(t);
      const next = sorted[index + 1];
      if (next) expect(t).toBeLessThan(next.start_ms);
    }
  });

  it("FR-GHOST-1: each bubble shows its kind, trigger and internal reasoning", () => {
    const { container } = renderTimeline();
    const interrupt = container.querySelector(
      "[data-testid='thought-bubble'][data-t-ms='35200']",
    ) as HTMLElement;
    expect(within(interrupt).getByText(/Interrupt · comfort level threshold/)).toBeInTheDocument();
    expect(
      within(interrupt).getByText(
        "Retry cost was not quantified; interrupt before a hand-wave lands.",
      ),
    ).toBeInTheDocument();
    expect(within(interrupt).getByText("Stress tester")).toBeInTheDocument();
  });

  it("FR-GHOST-2: agent filter chips hide and restore that agent's bubbles", async () => {
    const user = userEvent.setup();
    const { container } = renderTimeline();
    const total = MOCK_THOUGHT_EVENTS.length;
    const technical = MOCK_THOUGHT_EVENTS.filter((e) => e.agent === "technical").length;

    await user.click(screen.getByRole("button", { name: "Technical lead" }));
    expect(container.querySelectorAll("[data-agent='technical']")).toHaveLength(0);
    expect(container.querySelectorAll("[data-testid='thought-bubble']")).toHaveLength(
      total - technical,
    );

    await user.click(screen.getByRole("button", { name: "Technical lead" }));
    expect(container.querySelectorAll("[data-testid='thought-bubble']")).toHaveLength(total);
  });

  it("FR-GHOST-2: jump to Moment of Loss focuses and scrolls to the right turn", async () => {
    const user = userEvent.setup();
    renderTimeline();
    await user.click(screen.getByRole("button", { name: "Jump to Moment of Loss" }));
    expect(document.activeElement).toHaveAttribute("data-seq", String(MOCK_MOMENT_OF_LOSS.seq));
    expect(scrollIntoView).toHaveBeenCalledWith(expect.objectContaining({ block: "center" }));
  });

  it("FR-GHOST-2: the jump control is disabled when the report has no Moment of Loss", () => {
    render(<GhostTimeline transcript={MOCK_TURNS} thoughtEvents={[]} momentOfLossTMs={null} />);
    expect(screen.getByRole("button", { name: "Jump to Moment of Loss" })).toBeDisabled();
  });

  it("FR-GHOST-3: renders every stress interrupt event", () => {
    const { container } = renderTimeline();
    const expected = MOCK_THOUGHT_EVENTS.filter(
      (e) => e.agent === "stress" && e.kind === "interrupt",
    ).length;
    expect(expected).toBeGreaterThanOrEqual(2);
    expect(container.querySelectorAll("[data-agent='stress'][data-kind='interrupt']")).toHaveLength(
      expected,
    );
  });

  it("FR-GHOST-3: renders the quality drop from the evaluator lane", () => {
    const { container } = renderTimeline();
    expect(
      container.querySelectorAll("[data-agent='evaluator'][data-kind='quality_drop']"),
    ).toHaveLength(1);
  });
});
