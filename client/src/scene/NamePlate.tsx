import { Html } from "@react-three/drei";
import { cn } from "@/lib/utils";
import { type AgentId, useRoomStore } from "@/stores";
import { PERSONAS, SEATS } from "./config";

const ACCENT_CLASS: Record<AgentId, string> = {
  technical: "text-agent-technical",
  hr: "text-agent-hr",
  stress: "text-agent-stress",
};

/** Persona name and role placard on the table in front of a seat (FR-UI-5). */
export function NamePlate({ agentId }: { agentId: AgentId }) {
  const active = useRoomStore((s) => s.activeAgent === agentId);
  const persona = PERSONAS[agentId];
  return (
    <Html position={SEATS[agentId].placardPosition} center>
      <div
        data-testid={`name-plate-${agentId}`}
        className={cn(
          "flex min-w-32 flex-col items-center rounded-pill border bg-surface-2/90 px-sm py-xxs text-center",
          active ? "border-primary" : "border-hairline",
        )}
      >
        <span className="text-caption font-medium text-ink">{persona.name}</span>
        <span className={cn("text-caption", ACCENT_CLASS[agentId])}>{persona.role}</span>
      </div>
    </Html>
  );
}
