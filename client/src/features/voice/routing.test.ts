import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  resetSessionStores,
  useAudioStore,
  useEditorStore,
  useMetricsStore,
  useNoticeStore,
  useRoomStore,
  useTranscriptStore,
} from "@/stores";
import { type RouteDeps, routeBotOutput, routeServerMessage, routeUserInput } from "./routing";
import { envelopeAt } from "./ttsFallback";

function deps(overrides: Partial<RouteDeps> = {}): RouteDeps {
  return {
    now: () => 1_000_000,
    speakFallback: vi.fn(),
    notify: vi.fn(),
    ...overrides,
  };
}

describe("routeServerMessage", () => {
  beforeEach(() => resetSessionStores());

  it("FR-UI-2: agent.state updates the agent presence and active speaker", () => {
    routeServerMessage(
      { type: "agent.state", agent: "hr", pose: "engaged", speaking: true, ts_ms: 1 },
      deps(),
    );
    const room = useRoomStore.getState();
    expect(room.agents.hr).toEqual({ pose: "engaged", speaking: true });
    expect(room.activeAgent).toBe("hr");
  });

  it("FR-UI-3: phase.change converts session-relative ends_at_ms to wall clock", () => {
    routeServerMessage(
      { type: "phase.change", phase: "coding", ends_at_ms: 600_000, ts_ms: 100_000 },
      deps({ now: () => 1_000_000 }),
    );
    expect(useRoomStore.getState().phase).toBe("coding");
    // Remaining time is ends_at_ms - ts_ms = 500 s, counted from the receive time.
    expect(useRoomStore.getState().phaseEndsAt).toBe(1_500_000);
  });

  it("FR-UI-6: metrics.update pushes a snapshot to the metrics store", () => {
    routeServerMessage(
      { type: "metrics.update", confidence: 0.4, clarity: 0.5, technical_accuracy: 0.6, ts_ms: 9 },
      deps(),
    );
    const metrics = useMetricsStore.getState();
    expect(metrics.confidence).toBe(0.4);
    expect(metrics.technicalAccuracy).toBe(0.6);
    expect(metrics.history).toEqual([
      { confidence: 0.4, clarity: 0.5, technicalAccuracy: 0.6, tsMs: 9 },
    ]);
  });

  it("opens the problem in the editor on code.open", () => {
    routeServerMessage({ type: "code.open", problem_id: "p-1", ts_ms: 1 }, deps());
    expect(useEditorStore.getState().open).toBe(true);
    expect(useEditorStore.getState().problemId).toBe("p-1");
  });

  it("stores the code.result in the editor store", () => {
    routeServerMessage(
      {
        type: "code.result",
        submission_id: "s-1",
        kind: "submit",
        passed: 1,
        total: 2,
        failing: ["edge"],
        status: "ok",
        ts_ms: 2,
      },
      deps(),
    );
    expect(useEditorStore.getState().lastResult?.failing).toEqual(["edge"]);
  });

  it("FR-UI-7: session.notice is stored, persisted as a banner when degraded, and toasted", () => {
    const d = deps();
    routeServerMessage(
      {
        type: "session.notice",
        level: "warning",
        code: "tts_fallback",
        message: "Using system voice",
      },
      d,
    );
    expect(useNoticeStore.getState().banners.tts_fallback?.message).toBe("Using system voice");
    expect(d.notify).toHaveBeenCalledWith(expect.objectContaining({ code: "tts_fallback" }));
  });

  it("records session.ending with a wall-clock deadline", () => {
    routeServerMessage({ type: "session.ending", reason: "time_limit", in_ms: 60_000 }, deps());
    expect(useRoomStore.getState().ending).toEqual({ reason: "time_limit", at: 1_060_000 });
  });

  it("speaks tts.fallback text through the fallback driver", () => {
    const d = deps();
    routeServerMessage({ type: "tts.fallback", agent: "stress", text: "Explain that." }, d);
    expect(d.speakFallback).toHaveBeenCalledWith("stress", "Explain that.");
  });

  it("ignores unknown, malformed and null payloads without touching stores", () => {
    const d = deps();
    expect(routeServerMessage({ type: "agent.state", agent: "boss" }, d)).toEqual({
      handled: false,
    });
    expect(routeServerMessage({ type: "mystery.event" }, d)).toEqual({ handled: false });
    expect(routeServerMessage(null, d)).toEqual({ handled: false });
    expect(routeServerMessage("hello", d)).toEqual({ handled: false });
    expect(useRoomStore.getState().phase).toBeNull();
    expect(d.notify).not.toHaveBeenCalled();
  });
});

describe("transcript routing", () => {
  beforeEach(() => resetSessionStores());

  it("FR-VOICE-7: final candidate transcription becomes a caption; interim goes to partial", () => {
    routeUserInput({ text: "hel", input_type: "transcription", final: false });
    expect(useTranscriptStore.getState().partial).toEqual({ speaker: "candidate", text: "hel" });
    routeUserInput({ text: "hello there", input_type: "transcription", final: true });
    expect(useTranscriptStore.getState().segments.at(-1)?.text).toBe("hello there");
    expect(useTranscriptStore.getState().partial).toBeNull();
  });

  it("FR-VOICE-7: backchannel input is not captioned", () => {
    routeUserInput({ text: "mhm", input_type: "backchannel", final: true });
    expect(useTranscriptStore.getState().segments).toHaveLength(0);
  });

  it("FR-VOICE-7: bot sentences are attributed to the active agent; tokens are skipped", () => {
    useRoomStore.getState().setAgentState("stress", "aggressive", true);
    routeBotOutput({ text: "Push harder.", output_type: "token" });
    routeBotOutput({ text: "Push harder.", output_type: "sentence" });
    expect(useTranscriptStore.getState().segments).toEqual([
      expect.objectContaining({ speaker: "stress", text: "Push harder." }),
    ]);
  });
});

describe("tts fallback envelope", () => {
  it("FR-UI-4: envelope stays within a bounded mouth range", () => {
    for (let t = 0; t < 2_000; t += 37) {
      const v = envelopeAt(t);
      expect(v).toBeGreaterThanOrEqual(0.3);
      expect(v).toBeLessThanOrEqual(0.55);
    }
    expect(useAudioStore.getState().botAmplitude).toBe(0);
  });
});
