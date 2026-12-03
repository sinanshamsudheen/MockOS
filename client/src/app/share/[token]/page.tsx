import { SharedReportScreen } from "@/features/evaluation";

export const metadata = { title: "Shared report", robots: { index: false } };

export default async function SharedReportPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <main className="mx-auto w-full max-w-content px-lg py-xl">
      <SharedReportScreen token={token} />
    </main>
  );
}
