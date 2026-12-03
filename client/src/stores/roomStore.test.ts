import { beforeEach, describe, expect, it } from "vitest";
import { useRoomStore } from "./roomStore";

describe("roomStore", () => {
  beforeEach(() => useRoomStore.getState().reset());

  it("FR-UI-2: the last agent to start speaking becomes the active agent", () => {
    useRoomStore.getState().setAgentState("hr", "engaged", true);
    expect(useRoomStore.getState().activeAgent).toBe("hr");
    useRoomStore.getState().setAgentState("hr", "engaged", false);
    expect(useRoomStore.getState().activeAgent).toBe("hr");
    expect(useRoomStore.getState().agents.hr.speaking).toBe(false);
    useRoomStore.getState().setAgentState("technical", "thinking", true);
    expect(useRoomStore.getState().activeAgent).toBe("technical");
  });
});
