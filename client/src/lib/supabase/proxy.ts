import { createServerClient } from "@supabase/ssr";
import { type NextRequest, NextResponse } from "next/server";
import { securityHeaders } from "@/lib/csp";
import { env } from "@/lib/env";

/** Route prefixes that require a signed-in user (the (app) route group). */
export const PROTECTED_PREFIXES = [
  "/dashboard",
  "/onboarding",
  "/interview",
  "/reports",
  "/contribute",
  "/admin",
  "/settings",
] as const;

export function isProtectedPath(pathname: string): boolean {
  return PROTECTED_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

/**
 * Refreshes the Supabase session cookie and guards (app) routes (docs/FRONTEND.md §1).
 * Uses only Web APIs so it runs on Cloudflare Workers.
 */
export async function updateSession(request: NextRequest): Promise<NextResponse> {
  let response = NextResponse.next({ request });
  const supabase = createServerClient(
    env.NEXT_PUBLIC_SUPABASE_URL,
    env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY,
    {
      cookies: {
        getAll: () => request.cookies.getAll(),
        setAll: (toSet) => {
          for (const { name, value } of toSet) request.cookies.set(name, value);
          response = NextResponse.next({ request });
          for (const { name, value, options } of toSet) response.cookies.set(name, value, options);
        },
      },
    },
  );

  const {
    data: { user },
  } = await supabase.auth.getUser();

  if (!user && isProtectedPath(request.nextUrl.pathname)) {
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.search = `?next=${encodeURIComponent(request.nextUrl.pathname)}`;
    return NextResponse.redirect(url);
  }
  // Production only: the Vite dev server needs eval/HMR websockets that the CSP forbids.
  if (process.env.NODE_ENV === "production") {
    const headers = securityHeaders({
      supabaseUrl: env.NEXT_PUBLIC_SUPABASE_URL,
      apiBaseUrl: env.NEXT_PUBLIC_API_BASE_URL,
    });
    for (const [name, value] of Object.entries(headers)) response.headers.set(name, value);
  }
  return response;
}
