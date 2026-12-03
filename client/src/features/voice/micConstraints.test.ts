import { describe, expect, it, vi } from "vitest";
import { applyMicConstraints, MIC_CONSTRAINTS } from "./micConstraints";

describe("applyMicConstraints", () => {
  it("FR-VOICE-1: enforces echo cancellation, noise suppression and AGC on the live mic track", async () => {
    const applyConstraints = vi.fn().mockResolvedValue(undefined);
    const track = { applyConstraints } as unknown as MediaStreamTrack;
    await expect(applyMicConstraints(track)).resolves.toBe(true);
    expect(applyConstraints).toHaveBeenCalledWith(MIC_CONSTRAINTS);
  });

  it("is a no-op without a track and reports rejected constraints", async () => {
    await expect(applyMicConstraints(undefined)).resolves.toBe(false);
    const track = {
      applyConstraints: vi.fn().mockRejectedValue(new Error("OverconstrainedError")),
    } as unknown as MediaStreamTrack;
    await expect(applyMicConstraints(track)).resolves.toBe(false);
  });
});
