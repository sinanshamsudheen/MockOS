import { AGENT_IDS, type AgentId } from "@/stores";
import { colorOf } from "./colors";
import { SEAT_HEIGHT, SEATS, type Seat, TABLE_HEIGHT, TABLE_RADIUS } from "./config";

/** Procedural room at real scale (metres): floor, two walls, round table, and a chair per seat. */
export function Room() {
  return (
    <group>
      <mesh rotation={[-Math.PI / 2, 0, 0]}>
        <planeGeometry args={[12, 12]} />
        <meshStandardMaterial color={colorOf("surface-1")} roughness={0.9} />
      </mesh>
      <mesh position={[0, 2, -3.2]}>
        <planeGeometry args={[12, 4]} />
        <meshStandardMaterial color={colorOf("surface-3")} roughness={0.95} />
      </mesh>
      <mesh position={[-4, 2, 0]} rotation={[0, Math.PI / 2, 0]}>
        <planeGeometry args={[12, 4]} />
        <meshStandardMaterial color={colorOf("surface-2")} roughness={0.95} />
      </mesh>
      <mesh position={[4, 2, 0]} rotation={[0, -Math.PI / 2, 0]}>
        <planeGeometry args={[12, 4]} />
        <meshStandardMaterial color={colorOf("surface-2")} roughness={0.95} />
      </mesh>

      <mesh position={[0, TABLE_HEIGHT - 0.025, 0]}>
        <cylinderGeometry args={[TABLE_RADIUS, TABLE_RADIUS, 0.05, 48]} />
        <meshStandardMaterial color={colorOf("surface-4")} roughness={0.35} metalness={0.1} />
      </mesh>
      <mesh position={[0, (TABLE_HEIGHT - 0.05) / 2, 0]}>
        <cylinderGeometry args={[0.08, 0.2, TABLE_HEIGHT - 0.05, 16]} />
        <meshStandardMaterial color={colorOf("hairline-strong")} />
      </mesh>

      {AGENT_IDS.map((agent) => (
        <Chair key={agent} agent={agent} />
      ))}
    </group>
  );
}

function Chair({ agent }: { agent: AgentId }) {
  const seat: Seat = SEATS[agent];
  const material = colorOf("hairline-strong");
  return (
    <group position={[seat.position[0], 0, seat.position[2]]} rotation={[0, seat.yaw, 0]}>
      <mesh position={[0, SEAT_HEIGHT - 0.03, 0]}>
        <boxGeometry args={[0.46, 0.06, 0.46]} />
        <meshStandardMaterial color={material} roughness={0.8} />
      </mesh>
      <mesh position={[0, SEAT_HEIGHT + 0.22, -0.22]}>
        <boxGeometry args={[0.46, 0.5, 0.05]} />
        <meshStandardMaterial color={material} roughness={0.8} />
      </mesh>
      <mesh position={[0, SEAT_HEIGHT / 2, 0]}>
        <cylinderGeometry args={[0.04, 0.04, SEAT_HEIGHT, 8]} />
        <meshStandardMaterial color={material} roughness={0.8} />
      </mesh>
    </group>
  );
}
