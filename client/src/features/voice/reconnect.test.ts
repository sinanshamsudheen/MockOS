import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createReconnectController, RECONNECT_BUDGET_MS } from "./reconnect";

function setup(attempt: () => Promise<void>) {
  const callbacks = {
    onReconnecting: vi.fn(),
    onRecovered: vi.fn(),
    onGiveUp: vi.fn(),
  };
  const controller = createReconnectController({
    attempt,
    now: () => Date.now(),
    setTimer: (fn, ms) => setTimeout(fn, ms),
    clearTimer: (h) => clearTimeout(h as ReturnType<typeof setTimeout>),
    ...callbacks,
  });
  return { controller, ...callbacks };
}

describe("reconnect controller (docs/FRONTEND.md §3)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("reconnect gives up after 30 s and never retries after that", async () => {
    const attempt = vi.fn(() => Promise.reject(new Error("offline")));
    const { controller, onReconnecting, onGiveUp, onRecovered } = setup(attempt);

    controller.start();
    expect(onReconnecting).toHaveBeenCalledTimes(1);

    await vi.advanceTimersByTimeAsync(RECONNECT_BUDGET_MS - 1);
    expect(onGiveUp).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(onGiveUp).toHaveBeenCalledTimes(1);
    expect(controller.isActive()).toBe(false);

    const attemptsAtGiveUp = attempt.mock.calls.length;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(attempt.mock.calls.length).toBe(attemptsAtGiveUp);
    expect(onGiveUp).toHaveBeenCalledTimes(1);
    expect(onRecovered).not.toHaveBeenCalled();
  });

  it("recovers when a later attempt connects", async () => {
    let calls = 0;
    const attempt = vi.fn(() => {
      calls += 1;
      return calls < 3 ? Promise.reject(new Error("busy")) : Promise.resolve();
    });
    const { controller, onRecovered, onGiveUp } = setup(attempt);
    controller.start();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(onRecovered).toHaveBeenCalledTimes(1);
    expect(onGiveUp).not.toHaveBeenCalled();
    expect(controller.isActive()).toBe(false);
  });

  it("gives an attempt that hangs its own timeout and keeps retrying", async () => {
    const attempt = vi.fn(() => new Promise<void>(() => {}));
    const { controller, onGiveUp } = setup(attempt);
    controller.start();
    await vi.advanceTimersByTimeAsync(RECONNECT_BUDGET_MS);
    expect(attempt.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(onGiveUp).toHaveBeenCalledTimes(1);
  });

  it("stop() cancels silently", async () => {
    const attempt = vi.fn(() => Promise.reject(new Error("x")));
    const { controller, onGiveUp, onRecovered } = setup(attempt);
    controller.start();
    controller.stop();
    await vi.advanceTimersByTimeAsync(RECONNECT_BUDGET_MS * 2);
    expect(onGiveUp).not.toHaveBeenCalled();
    expect(onRecovered).not.toHaveBeenCalled();
  });
});
