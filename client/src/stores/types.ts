// Realtime domain types shared by stores, scene and features. Re-exported from the
// generated realtime contract via lib/api so scene/ never imports gen/ directly.
import type { AgentId, Phase, Pose } from "@/lib/api";

export type { AgentId, Phase, Pose };

export const AGENT_IDS = ["technical", "hr", "stress"] as const satisfies readonly AgentId[];

export type Speaker = AgentId | "candidate";

export type ConnectionState =
  | "idle"
  | "connecting"
  | "connected"
  | "reconnecting"
  | "disconnected"
  | "failed";
