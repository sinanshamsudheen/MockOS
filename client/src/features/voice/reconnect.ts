// Reconnect policy (docs/FRONTEND.md §3): after a drop, retry with a fresh offer for at most
// 30 s from the first drop. Pure: timers and the attempt are injected, so it runs without Pipecat.

export const RECONNECT_BUDGET_MS = 30_000;
export const ATTEMPT_TIMEOUT_MS = 10_000;
const RETRY_DELAYS_MS = [500, 1_000, 2_000, 4_000] as const;

export type ReconnectDeps = {
  /** One connect attempt (new SDP offer). Resolves when connected, rejects on failure. */
  attempt: () => Promise<void>;
  now: () => number;
  setTimer: (fn: () => void, ms: number) => unknown;
  clearTimer: (handle: unknown) => void;
  onReconnecting: () => void;
  onRecovered: () => void;
  onGiveUp: () => void;
  budgetMs?: number;
  attemptTimeoutMs?: number;
};

export type ReconnectController = {
  /** Begin the 30 s window. No-op if one is already running. */
  start: () => void;
  /** Abort without callbacks (intentional disconnect). */
  stop: () => void;
  isActive: () => boolean;
};

export function createReconnectController(deps: ReconnectDeps): ReconnectController {
  const budgetMs = deps.budgetMs ?? RECONNECT_BUDGET_MS;
  const attemptTimeoutMs = deps.attemptTimeoutMs ?? ATTEMPT_TIMEOUT_MS;
  let active = false;
  let deadline = 0;
  let deadlineTimer: unknown;
  let retryTimer: unknown;
  let attemptNo = 0;

  const clearTimers = () => {
    deps.clearTimer(deadlineTimer);
    deps.clearTimer(retryTimer);
    deadlineTimer = undefined;
    retryTimer = undefined;
  };

  const giveUp = () => {
    if (!active) return;
    active = false;
    clearTimers();
    deps.onGiveUp();
  };

  const runAttempt = (): Promise<void> =>
    new Promise<void>((resolve, reject) => {
      const timer = deps.setTimer(() => reject(new Error("attempt timed out")), attemptTimeoutMs);
      deps.attempt().then(
        () => {
          deps.clearTimer(timer);
          resolve();
        },
        (error: unknown) => {
          deps.clearTimer(timer);
          reject(error);
        },
      );
    });

  const scheduleAttempt = () => {
    const delay = RETRY_DELAYS_MS[Math.min(attemptNo, RETRY_DELAYS_MS.length - 1)] ?? 0;
    attemptNo += 1;
    retryTimer = deps.setTimer(() => {
      retryTimer = undefined;
      if (!active) return;
      runAttempt().then(
        () => {
          if (!active) return;
          active = false;
          clearTimers();
          deps.onRecovered();
        },
        () => {
          if (!active) return;
          if (deps.now() >= deadline) giveUp();
          else scheduleAttempt();
        },
      );
    }, delay);
  };

  return {
    start: () => {
      if (active) return;
      active = true;
      attemptNo = 0;
      deadline = deps.now() + budgetMs;
      deadlineTimer = deps.setTimer(giveUp, budgetMs);
      deps.onReconnecting();
      scheduleAttempt();
    },
    stop: () => {
      active = false;
      clearTimers();
    },
    isActive: () => active,
  };
}
