import { PipecatClient } from "@pipecat-ai/client-js";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FAKE_SCRIPT, planScript } from "../script";
import { FakeTransport } from "./FakeTransport";

type Event = { at: number; kind: string; type?: string; agent?: string };

describe("FakeTransport", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("FR-VOICE-7: plays the script in time order and resolves connect on bot-ready", async () => {
    const events: Event[] = [];
    const start = Date.now();
    const record = (kind: string, extra: Partial<Event> = {}) =>
      events.push({ at: Date.now() - start, kind, ...extra });

    const transport = new FakeTransport({ speed: 1 });
    const client = new PipecatClient({
      transport,
      enableMic: false,
      enableCam: false,
      callbacks: {
        onServerMessage: (data) => {
          const msg = data as { type: string; agent?: string };
          record("server", { type: msg.type, agent: msg.agent });
        },
        onUserInput: () => record("user-input"),
        onBotOutput: () => record("bot-output"),
        onBotStartedSpeaking: () => record("bot-started"),
      },
    });

    const connected = client.connect();
    await vi.advanceTimersByTimeAsync(0);
    await expect(connected).resolves.toBeDefined();

    await vi.advanceTimersByTimeAsync(FAKE_SCRIPT.at(-1)?.at ?? 0);
    await vi.runAllTimersAsync();

    // bot-stopped-speaking is not in this callback set, so those entries are not recorded.
    const expectedCount = FAKE_SCRIPT.filter((e) => !(e.kind === "bot-speaking" && !e.on)).length;
    expect(events).toHaveLength(expectedCount);
    const times = events.map((e) => e.at);
    expect([...times].sort((a, b) => a - b)).toEqual(times);
    expect(events[0]).toMatchObject({ kind: "server", type: "phase.change" });

    const types = new Set(events.map((e) => e.type));
    for (const t of [
      "phase.change",
      "agent.state",
      "metrics.update",
      "code.open",
      "code.result",
      "session.notice",
    ]) {
      expect(types.has(t)).toBe(true);
    }
    const agents = new Set(events.filter((e) => e.type === "agent.state").map((e) => e.agent));
    expect(agents).toEqual(new Set(["technical", "hr", "stress"]));
    expect(events.filter((e) => e.kind === "bot-output").length).toBeGreaterThanOrEqual(2);
    expect(events.some((e) => e.kind === "user-input")).toBe(true);
  });

  it("FR-VOICE-7: speed compresses the timeline", () => {
    const planned = planScript(FAKE_SCRIPT, 10);
    expect(planned.at(-1)?.delayMs).toBeCloseTo((FAKE_SCRIPT.at(-1)?.at ?? 0) / 10);
  });

  it("records client messages the app sends", async () => {
    const transport = new FakeTransport({ script: [] });
    const client = new PipecatClient({ transport, enableMic: false, enableCam: false });
    const connected = client.connect();
    await vi.advanceTimersByTimeAsync(0);
    await connected;
    client.sendClientMessage("editor.focus", { focused: true });
    expect(transport.sent).toHaveLength(1);
    expect(transport.sent[0]?.data).toEqual({ t: "editor.focus", d: { focused: true } });
  });

  it("stops the script on disconnect", async () => {
    const transport = new FakeTransport({ speed: 1 });
    const onServerMessage = vi.fn();
    const client = new PipecatClient({
      transport,
      enableMic: false,
      enableCam: false,
      callbacks: { onServerMessage },
    });
    const connected = client.connect();
    await vi.advanceTimersByTimeAsync(0);
    await connected;
    await client.disconnect();
    const before = onServerMessage.mock.calls.length;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(onServerMessage.mock.calls.length).toBe(before);
  });
});
