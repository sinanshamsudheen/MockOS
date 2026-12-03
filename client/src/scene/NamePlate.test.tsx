import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AGENT_IDS } from "@/stores";
import { PERSONAS } from "./config";
import { NamePlate } from "./NamePlate";

// drei's Html needs an R3F canvas; render its children inline instead.
vi.mock("@react-three/drei", async () => {
  const React = await import("react");
  return {
    Html: ({ children }: { children: React.ReactNode }) =>
      React.createElement("div", null, children),
  };
});

describe("NamePlate", () => {
  it("FR-UI-5: each seat gets a name plate with the persona's name and role", () => {
    render(
      <>
        {AGENT_IDS.map((agent) => (
          <NamePlate key={agent} agentId={agent} />
        ))}
      </>,
    );
    expect(screen.getAllByTestId(/^name-plate-/)).toHaveLength(3);
    for (const agent of AGENT_IDS) {
      const plate = screen.getByTestId(`name-plate-${agent}`);
      expect(within(plate).getByText(PERSONAS[agent].name)).toBeInTheDocument();
      expect(within(plate).getByText(PERSONAS[agent].role)).toBeInTheDocument();
    }
  });
});
