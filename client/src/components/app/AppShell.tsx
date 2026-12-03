"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/dashboard", label: "Dashboard" },
  { href: "/interview/new", label: "New interview" },
  { href: "/contribute", label: "Contribute" },
  { href: "/settings", label: "Settings" },
] as const;

/** Top navigation for the signed-in (app) route group (DESIGN.md top-nav: 56 px, canvas). */
export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();

  async function signOut() {
    await getSupabaseBrowserClient().auth.signOut();
    router.push("/");
    router.refresh();
  }

  // The live room is a full-viewport surface with its own chrome (docs/FRONTEND.md §7); the nav
  // and page padding would push its controls below the fold. /interview/new is setup, not the room.
  if (/^\/interview\/[^/]+$/.test(pathname) && pathname !== "/interview/new") {
    return <>{children}</>;
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-40 border-b border-hairline bg-canvas">
        <nav
          aria-label="Main"
          className="mx-auto flex h-14 max-w-content items-center gap-lg px-lg text-body-sm"
        >
          <Link href="/dashboard" className="font-semibold text-ink">
            MockOS
          </Link>
          <ul className="flex items-center gap-md">
            {NAV.map((item) => {
              const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "rounded-md px-xs py-xxs text-ink-subtle hover:text-ink",
                      active && "text-ink",
                    )}
                  >
                    {item.label}
                  </Link>
                </li>
              );
            })}
          </ul>
          <Button variant="ghost" size="sm" className="ml-auto" onClick={signOut}>
            Sign out
          </Button>
        </nav>
      </header>
      <main className="mx-auto w-full max-w-content flex-1 px-lg py-xl">{children}</main>
    </div>
  );
}
