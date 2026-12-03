// Key-light levels per seat (FR-UI-2): the speaker's light is full, others are dimmed to 60 %.
import type { AgentId } from "@/stores";
import { INACTIVE_LIGHT_LEVEL } from "./config";

/** Multiplier for a seat's key light. With no active speaker, every seat is fully lit. */
export function keyLightLevel(seat: AgentId, active: AgentId | null): number {
  return active === null || active === seat ? 1 : INACTIVE_LIGHT_LEVEL;
}
