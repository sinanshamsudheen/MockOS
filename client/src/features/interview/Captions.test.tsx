import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { resetSessionStores, useTranscriptStore } from "@/stores";
import { Captions } from "./Captions";

describe("Captions", () => {
  beforeEach(() => resetSessionStores());

  it("FR-VOICE-7: shows the last two caption lines with speaker labels, not colour alone", () => {
    const t = useTranscriptStore.getState();
    t.addFinal("hr", "First line.");
    t.addFinal("candidate", "Second line.");
    t.addFinal("stress", "Third line.");
    render(<Captions />);

    const captions = screen.getByTestId("captions");
    expect(captions).not.toHaveTextContent("First line.");
    expect(captions).toHaveTextContent("You: Second line.");
    expect(captions).toHaveTextContent("Stress Tester: Third line.");
    expect(screen.getByText("Stress Tester:")).toHaveClass("text-agent-stress");
  });
});
