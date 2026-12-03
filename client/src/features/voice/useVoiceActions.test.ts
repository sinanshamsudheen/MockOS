import { describe, expect, it, vi } from "vitest";
import { sendBestEffort } from "./useVoiceActions";

describe("sendBestEffort", () => {
  it("sends the RTVI client message when the transport is ready", () => {
    const sendClientMessage = vi.fn();
    expect(sendBestEffort({ sendClientMessage }, "candidate.end_session")).toBe(true);
    expect(sendClientMessage).toHaveBeenCalledWith("candidate.end_session", {});
  });

  it("never throws when the transport is not ready, so ending the interview still proceeds", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const sendClientMessage = vi.fn(() => {
      throw new Error("transport not ready");
    });
    expect(() => sendBestEffort({ sendClientMessage }, "candidate.end_session")).not.toThrow();
    expect(sendBestEffort({ sendClientMessage }, "candidate.end_session")).toBe(false);
    expect(sendBestEffort(undefined, "candidate.request_repeat")).toBe(false);
    warn.mockRestore();
  });
});
