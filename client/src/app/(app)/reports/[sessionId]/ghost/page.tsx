import { GhostScreen } from "@/features/evaluation";

export const metadata = { title: "Ghost Mode" };

export default async function GhostPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = await params;
  return <GhostScreen sessionId={sessionId} />;
}
