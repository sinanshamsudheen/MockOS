"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { setTokenGetter } from "@/lib/api";
import { env } from "@/lib/env";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

const mockingEnabled = env.NEXT_PUBLIC_API_MOCKING === "enabled";

async function startMocking(): Promise<void> {
  if (!mockingEnabled) return;
  const { worker } = await import("@/mocks/browser");
  await worker.start({ onUnhandledFrame: "bypass", quiet: true });
}

export function Providers({ children }: { children: ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { staleTime: 30_000, retry: 1, refetchOnWindowFocus: false } },
      }),
  );
  const [ready, setReady] = useState(!mockingEnabled);

  useEffect(() => {
    const supabase = getSupabaseBrowserClient();
    setTokenGetter(async () => (await supabase.auth.getSession()).data.session?.access_token);
    let cancelled = false;
    void startMocking().then(() => {
      if (!cancelled) setReady(true);
    });
    return () => {
      cancelled = true;
      setTokenGetter(undefined);
    };
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        {ready ? children : null}
        <Toaster position="top-center" />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
