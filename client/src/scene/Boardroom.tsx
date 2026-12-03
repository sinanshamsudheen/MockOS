"use client";

import { PerformanceMonitor, useProgress } from "@react-three/drei";
import { Canvas } from "@react-three/fiber";
import { Suspense, useCallback, useState } from "react";
import { cn } from "@/lib/utils";
import { AGENT_IDS, type AgentId } from "@/stores";
import { Avatar } from "./Avatar";
import { CameraRig } from "./CameraRig";
import { colorOf } from "./colors";
import { CAMERA_FOV, CANDIDATE_EYE, DPR_RANGE } from "./config";
import { Lighting } from "./Lighting";
import { NamePlate } from "./NamePlate";
import { Room } from "./Room";
import { SceneReady } from "./SceneReady";

export type BoardroomProps = {
  className?: string;
  /** Called once when every avatar GLB has loaded (drives RTVI `client.ready`). */
  onReady?: () => void;
};

/**
 * The interview boardroom: three panellists on the far arc of a round table, the candidate at the
 * near end (FR-UI-1). Client-only; load it with next/dynamic({ ssr: false }).
 */
export function Boardroom({ className, onReady }: BoardroomProps) {
  const [dpr, setDpr] = useState<[number, number]>(DPR_RANGE.full);
  const [loaded, setLoaded] = useState<ReadonlySet<AgentId>>(() => new Set());
  const markLoaded = useCallback(
    (agent: AgentId) => setLoaded((prev) => (prev.has(agent) ? prev : new Set([...prev, agent]))),
    [],
  );

  return (
    <div
      data-testid="boardroom"
      data-avatars-loaded={loaded.size}
      className={cn("relative h-full w-full overflow-hidden bg-canvas", className)}
    >
      <Canvas
        role="img"
        aria-label="Interview boardroom. Three panellists sit around a round table facing the candidate's seat at the near end. The speaking panellist is highlighted."
        camera={{ fov: CAMERA_FOV, position: CANDIDATE_EYE, near: 0.05, far: 50 }}
        dpr={dpr}
        gl={{ antialias: true }}
      >
        <color attach="background" args={[colorOf("canvas")]} />
        <PerformanceMonitor
          onDecline={() => setDpr(DPR_RANGE.reduced)}
          onIncline={() => setDpr(DPR_RANGE.full)}
        />
        <Lighting />
        <CameraRig />
        <Room />
        <Suspense fallback={null}>
          {AGENT_IDS.map((agent) => (
            <Avatar key={agent} agentId={agent} onLoaded={markLoaded} />
          ))}
          <SceneReady onReady={onReady} />
        </Suspense>
        {AGENT_IDS.map((agent) => (
          <NamePlate key={agent} agentId={agent} />
        ))}
      </Canvas>
      <LoadingOverlay />
    </div>
  );
}

function LoadingOverlay() {
  const { active, progress } = useProgress();
  if (!active) return null;
  return (
    <output className="absolute inset-0 flex items-center justify-center bg-canvas text-body text-ink-subtle">
      Loading boardroom… {Math.round(progress)}%
    </output>
  );
}
