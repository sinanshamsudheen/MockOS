import { useFrame } from "@react-three/fiber";
import { useRef } from "react";
import type { PointLight } from "three";
import { AGENT_IDS, type AgentId, useRoomStore } from "@/stores";
import { colorOf } from "./colors";
import { CANDIDATE_EYE, KEY_LIGHT_INTENSITY, SEATS } from "./config";
import { keyLightLevel } from "./lightLevels";
import { damp, lerp } from "./math";

/** Ambient fill plus one key light per seat (FR-UI-2). */
export function Lighting() {
  return (
    <>
      <ambientLight intensity={0.35} />
      {AGENT_IDS.map((agent) => (
        <KeyLight key={agent} agent={agent} />
      ))}
    </>
  );
}

/** Key light that eases toward its target level (full for the speaker, 60 % otherwise). */
function KeyLight({ agent }: { agent: AgentId }) {
  const ref = useRef<PointLight>(null);
  const seat = SEATS[agent];
  // Sits between the seat and the candidate, above head height, so it lights the speaker's face.
  const position: [number, number, number] = [
    lerp(seat.headPosition[0], CANDIDATE_EYE[0], 0.35),
    seat.headPosition[1] + 0.5,
    lerp(seat.headPosition[2], CANDIDATE_EYE[2], 0.35),
  ];

  useFrame((_, dt) => {
    const light = ref.current;
    if (!light) return;
    const target = KEY_LIGHT_INTENSITY * keyLightLevel(agent, useRoomStore.getState().activeAgent);
    light.intensity = damp(light.intensity, target, 8, dt);
  });

  return (
    <pointLight
      ref={ref}
      position={position}
      color={colorOf("ink")}
      intensity={KEY_LIGHT_INTENSITY * keyLightLevel(agent, null)}
      decay={2}
      distance={0}
    />
  );
}
