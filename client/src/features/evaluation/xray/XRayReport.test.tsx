import { render, screen, within } from "@testing-library/react";
import { beforeAll, describe, expect, it } from "vitest";
import { MOCK_MOMENT_OF_LOSS, MOCK_RADAR, MOCK_REPORT } from "@/mocks/scenarios/evaluation";
import { XRayReport } from "./XRayReport";

beforeAll(() => {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

describe("XRayReport (presentational)", () => {
  it("renders the X-Ray heading and the report root once data is present", () => {
    render(<XRayReport report={MOCK_REPORT} />);
    expect(screen.getByRole("heading", { level: 1, name: "X-Ray report" })).toBeInTheDocument();
    expect(screen.getByTestId("xray-report")).toBeInTheDocument();
  });

  it("FR-XRAY-1: tags each candidate answer with colour, icon-backed text label and border", () => {
    const { container } = render(<XRayReport report={MOCK_REPORT} />);
    const candidateTurns = container.querySelectorAll(
      '[data-testid="transcript-turn"][data-color]',
    );
    expect(candidateTurns).toHaveLength(6);
    expect(
      container.querySelectorAll('[data-testid="transcript-turn"][data-color="green"]'),
    ).toHaveLength(3);

    const weak = container.querySelector('[data-color="red"]') as HTMLElement;
    expect(within(weak).getByText("Weak answer")).toBeInTheDocument();
    expect(weak.className).toContain("border-l-danger");

    const yellow = container.querySelector('[data-color="yellow"]') as HTMLElement;
    expect(within(yellow).getByText("Partial answer")).toBeInTheDocument();
    expect(yellow.className).toContain("border-l-warning");
  });

  it("FR-XRAY-2: highlights every filler word inline and lists the counts", () => {
    const { container } = render(<XRayReport report={MOCK_REPORT} />);
    const marks = Array.from(container.querySelectorAll("mark")).map((m) => m.textContent);
    expect(marks).toEqual(["Um", "like", "I guess", "Basically", "uh"]);
    expect(screen.getByText("Um × 1")).toBeInTheDocument();
  });

  it("FR-XRAY-2: shows confidence, technical accuracy and pace against the target band", () => {
    render(<XRayReport report={MOCK_REPORT} />);
    expect(screen.getByText("71%")).toBeInTheDocument();
    expect(screen.getByText("74%")).toBeInTheDocument();
    expect(screen.getByText("138 wpm")).toBeInTheDocument();
    expect(screen.getByText("Within target (120–150 wpm)")).toBeInTheDocument();
  });

  it("FR-XRAY-3: radar has six axes and the company baseline, with a text equivalent", () => {
    render(<XRayReport report={MOCK_REPORT} />);
    const table = screen.getByRole("table", { name: /Scores by axis/ });
    expect(within(table).getAllByRole("rowheader")).toHaveLength(6);
    expect(
      within(table).getByRole("columnheader", { name: MOCK_RADAR.baseline_label }),
    ).toBeInTheDocument();
    expect(screen.getByText("Competency radar")).toBeInTheDocument();
    expect(screen.getByText(`Compared with ${MOCK_RADAR.baseline_label}`)).toBeInTheDocument();
  });

  it("FR-XRAY-4: Moment of Loss card shows the sentence, the drop and the next agent action", () => {
    render(<XRayReport report={MOCK_REPORT} />);
    const card = screen.getByText("Moment of Loss").closest("[data-slot='card']");
    expect(card).not.toBeNull();
    const scoped = within(card as HTMLElement);
    expect(scoped.getByText(`“${MOCK_MOMENT_OF_LOSS.sentence}”`)).toBeInTheDocument();
    expect(scoped.getByText(/Quality fell from 62% to 29% \(33 points\)/)).toBeInTheDocument();
    expect(scoped.getByText("Stress tester")).toBeInTheDocument();
    expect(scoped.getByText(MOCK_MOMENT_OF_LOSS.next_agent_action ?? "")).toBeInTheDocument();
  });

  it("renders the optional controls slot only when given one", () => {
    const { rerender } = render(<XRayReport report={MOCK_REPORT} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    rerender(
      <XRayReport report={MOCK_REPORT} controls={<button type="button">Owner action</button>} />,
    );
    expect(screen.getByRole("button", { name: "Owner action" })).toBeInTheDocument();
  });
});
