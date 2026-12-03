import { ReportScreen } from "@/features/evaluation";

export const metadata = { title: "X-Ray report" };

export default async function ReportPage({ params }: { params: Promise<{ sessionId: string }> }) {
  const { sessionId } = await params;
  return <ReportScreen sessionId={sessionId} />;
}
