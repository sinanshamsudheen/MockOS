"use client";

import { useCallback, useState } from "react";
import { CodePanel } from "@/features/code_exec";
import { LiveMetricsSidebar } from "@/features/evaluation";
import { InterviewRoom } from "@/features/interview";
import { Boardroom } from "@/scene";

export function BoardroomRoom({ sessionId }: { sessionId: string }) {
  // client.ready is sent only once the scene's GLBs have loaded (and audio is connected).
  const [sceneReady, setSceneReady] = useState(false);
  const markReady = useCallback(() => setSceneReady(true), []);
  return (
    <InterviewRoom
      sessionId={sessionId}
      sceneReady={sceneReady}
      scene={<Boardroom onReady={markReady} />}
      sidebar={<LiveMetricsSidebar />}
      codePanel={<CodePanel sessionId={sessionId} />}
    />
  );
}
