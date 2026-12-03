import { loadSharedReport, SharedReportScreen, SharedReportView } from "@/features/evaluation";
import { env } from "@/lib/env";

export const metadata = { title: "Shared report", robots: { index: false } };

// Public, no auth, server-rendered (docs/FRONTEND.md §1). With browser-side API mocking (dev/e2e,
// no backend) the server can't reach the API, so the same view is fetched client-side instead.
export default async function SharedReportPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return (
    <main className="mx-auto w-full max-w-content px-lg py-xl">
      {env.NEXT_PUBLIC_API_MOCKING === "enabled" ? (
        <SharedReportScreen token={token} />
      ) : (
        <SharedReportView result={await loadSharedReport(token)} />
      )}
    </main>
  );
}
