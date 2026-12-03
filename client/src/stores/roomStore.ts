import { create } from "zustand";
import { AGENT_IDS, type AgentId, type ConnectionState, type Phase, type Pose } from "./types";

export type AgentPresence = { pose: Pose; speaking: boolean };

export type SessionEnding = { reason: "time_limit" | "user" | "error"; at: number } | null;

export type RoomState = {
  agents: Record<AgentId, AgentPresence>;
  activeAgent: AgentId | null;
  phase: Phase | null;
  /** Wall-clock epoch ms when the current phase ends (derived from ends_at_ms). */
  phaseEndsAt: number | null;
  connection: ConnectionState;
  ending: SessionEnding;
  setAgentState: (agent: AgentId, pose: Pose, speaking: boolean) => void;
  setPhase: (phase: Phase, endsAt: number | null) => void;
  setConnection: (connection: ConnectionState) => void;
  setEnding: (ending: SessionEnding) => void;
  reset: () => void;
};

const DEFAULT_POSE: Record<AgentId, Pose> = {
  technical: "idle",
  hr: "idle",
  stress: "skeptical",
};

const initialAgents = (): Record<AgentId, AgentPresence> =>
  Object.fromEntries(
    AGENT_IDS.map((id) => [id, { pose: DEFAULT_POSE[id], speaking: false }]),
  ) as Record<AgentId, AgentPresence>;

const initial = () => ({
  agents: initialAgents(),
  activeAgent: null,
  phase: null,
  phaseEndsAt: null,
  connection: "idle" as ConnectionState,
  ending: null,
});

export const useRoomStore = create<RoomState>()((set) => ({
  ...initial(),
  setAgentState: (agent, pose, speaking) =>
    set((s) => ({
      agents: { ...s.agents, [agent]: { pose, speaking } },
      // The last agent to start speaking stays active (camera keeps framing it).
      activeAgent: speaking ? agent : s.activeAgent,
    })),
  setPhase: (phase, phaseEndsAt) => set({ phase, phaseEndsAt }),
  setConnection: (connection) => set({ connection }),
  setEnding: (ending) => set({ ending }),
  reset: () => set(initial()),
}));
