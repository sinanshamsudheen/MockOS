"use client";

import { CodePanel } from "@/features/code_exec";
import { LiveMetricsSidebar } from "@/features/evaluation";
import { InterviewRoom } from "@/features/interview";
import { Boardroom } from "@/scene";

export function BoardroomRoom({ sessionId }: { sessionId: string }) {
  return (
    <InterviewRoom
      sessionId={sessionId}
      scene={<Boardroom />}
      sidebar={<LiveMetricsSidebar />}
      codePanel={<CodePanel sessionId={sessionId} />}
    />
  );
}
