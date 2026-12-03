import { BoardroomClient } from "./BoardroomClient";

export const metadata = { title: "Boardroom" };

export default async function InterviewPage({
  params,
}: {
  params: Promise<{ sessionId: string }>;
}) {
  const { sessionId } = await params;
  return <BoardroomClient sessionId={sessionId} />;
}
