import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MicCheck } from "./MicCheck";

// jsdom has no media devices; install a stub the tests can spy on.
beforeEach(() => {
  Object.defineProperty(navigator, "mediaDevices", {
    value: { getUserMedia: vi.fn() },
    configurable: true,
  });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("MicCheck", () => {
  it("FR-VOICE-1: explains a blocked microphone and still lets the candidate continue", async () => {
    vi.spyOn(navigator.mediaDevices, "getUserMedia").mockRejectedValue(
      new DOMException("denied", "NotAllowedError"),
    );
    const onContinue = vi.fn();
    render(<MicCheck onContinue={onContinue} />);

    fireEvent.click(screen.getByRole("button", { name: "Allow microphone" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/blocked/i);

    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(onContinue).toHaveBeenCalledTimes(1);
  });

  it("FR-VOICE-1: requests the mic with echo cancellation, noise suppression and AGC on", async () => {
    const stop = vi.fn();
    const getUserMedia = vi
      .spyOn(navigator.mediaDevices, "getUserMedia")
      .mockResolvedValue({ getTracks: () => [{ stop }] } as unknown as MediaStream);
    render(<MicCheck onContinue={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Allow microphone" }));
    await waitFor(() => expect(screen.getByText("Microphone working.")).toBeInTheDocument());
    expect(getUserMedia).toHaveBeenCalledWith({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  });
});
