"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { type LoginFormValues, loginFormSchema, safeNextPath } from "./schemas";

type LoginScreenProps = {
  /** Post-login destination from the `next` search param. Relative paths only. */
  next?: string;
};

type LoginStatus =
  | { kind: "idle" }
  | { kind: "magic-link-sent"; email: string }
  | { kind: "error"; message: string };

/** Builds the Supabase redirect target: the lead's /auth/callback route exchanges the code. */
function callbackUrl(next: string): string {
  const url = new URL("/auth/callback", window.location.origin);
  url.searchParams.set("next", next);
  return url.toString();
}

/** FR-ACC-1: Google OAuth or email magic link via Supabase Auth. */
export function LoginScreen({ next }: LoginScreenProps) {
  const destination = safeNextPath(next);
  const [status, setStatus] = useState<LoginStatus>({ kind: "idle" });
  const form = useForm<LoginFormValues>({
    resolver: zodResolver(loginFormSchema),
    defaultValues: { email: "" },
  });

  async function signInWithGoogle() {
    setStatus({ kind: "idle" });
    const { error } = await getSupabaseBrowserClient().auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: callbackUrl(destination) },
    });
    if (error) setStatus({ kind: "error", message: error.message });
  }

  async function sendMagicLink({ email }: LoginFormValues) {
    setStatus({ kind: "idle" });
    const { error } = await getSupabaseBrowserClient().auth.signInWithOtp({
      email,
      options: { emailRedirectTo: callbackUrl(destination) },
    });
    if (error) {
      setStatus({ kind: "error", message: error.message });
      return;
    }
    setStatus({ kind: "magic-link-sent", email });
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-lg p-lg">
      <header className="flex flex-col gap-xs">
        <h1 className="text-headline text-ink">Sign in to MockOS</h1>
        <p className="text-body text-ink-muted">
          Continue with Google or get a one-time email link.
        </p>
      </header>

      <Button type="button" variant="outline" className="w-full" onClick={signInWithGoogle}>
        Continue with Google
      </Button>

      <div className="flex items-center gap-md text-caption text-ink-subtle">
        <span className="h-px flex-1 bg-hairline" aria-hidden="true" />
        or
        <span className="h-px flex-1 bg-hairline" aria-hidden="true" />
      </div>

      <form className="flex flex-col gap-md" onSubmit={form.handleSubmit(sendMagicLink)} noValidate>
        <div className="flex flex-col gap-xs">
          <Label htmlFor="login-email">Email</Label>
          <Input
            id="login-email"
            type="email"
            autoComplete="email"
            aria-invalid={form.formState.errors.email ? true : undefined}
            aria-describedby={form.formState.errors.email ? "login-email-error" : undefined}
            {...form.register("email")}
          />
          {form.formState.errors.email ? (
            <p id="login-email-error" role="alert" className="text-caption text-danger">
              {form.formState.errors.email.message}
            </p>
          ) : null}
        </div>
        <Button type="submit" disabled={form.formState.isSubmitting}>
          Email me a sign-in link
        </Button>
      </form>

      {status.kind === "magic-link-sent" ? (
        <output className="block text-body-sm text-success">
          Check your inbox for a sign-in link sent to {status.email}.
        </output>
      ) : null}
      {status.kind === "error" ? (
        <p role="alert" className="text-body-sm text-danger">
          {status.message}
        </p>
      ) : null}
    </main>
  );
}
