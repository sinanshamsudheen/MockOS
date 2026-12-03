import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithQuery } from "@/test/render";
import { LoginScreen } from "./LoginScreen";

const supabase = vi.hoisted(() => ({
  auth: {
    signInWithOAuth: vi.fn(),
    signInWithOtp: vi.fn(),
  },
}));

vi.mock("@/lib/supabase/client", () => ({
  getSupabaseBrowserClient: () => supabase,
}));

const callback = (next: string) =>
  `${window.location.origin}/auth/callback?next=${encodeURIComponent(next)}`;

describe("LoginScreen", () => {
  beforeEach(() => {
    supabase.auth.signInWithOAuth.mockResolvedValue({ data: {}, error: null });
    supabase.auth.signInWithOtp.mockResolvedValue({ data: {}, error: null });
  });

  it("FR-ACC-1: Google sign-in redirects through the auth callback to /dashboard", async () => {
    renderWithQuery(<LoginScreen />);

    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));

    expect(supabase.auth.signInWithOAuth).toHaveBeenCalledWith({
      provider: "google",
      options: { redirectTo: callback("/dashboard") },
    });
  });

  it("FR-ACC-1: email magic link is sent to the address with the same callback", async () => {
    renderWithQuery(<LoginScreen />);

    await userEvent.type(screen.getByLabelText("Email"), "asha@example.test");
    await userEvent.click(screen.getByRole("button", { name: "Email me a sign-in link" }));

    expect(supabase.auth.signInWithOtp).toHaveBeenCalledWith({
      email: "asha@example.test",
      options: { emailRedirectTo: callback("/dashboard") },
    });
    expect(
      await screen.findByText("Check your inbox for a sign-in link sent to asha@example.test."),
    ).toBeInTheDocument();
  });

  it("FR-ACC-1: honours a relative next path and rejects protocol-relative redirects", async () => {
    const { unmount } = renderWithQuery(<LoginScreen next="/interview/new" />);
    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));
    expect(supabase.auth.signInWithOAuth).toHaveBeenLastCalledWith({
      provider: "google",
      options: { redirectTo: callback("/interview/new") },
    });
    unmount();

    renderWithQuery(<LoginScreen next="//evil.test" />);
    await userEvent.click(screen.getByRole("button", { name: "Continue with Google" }));
    expect(supabase.auth.signInWithOAuth).toHaveBeenLastCalledWith({
      provider: "google",
      options: { redirectTo: callback("/dashboard") },
    });
  });

  it("FR-ACC-1: shows the Supabase error when the magic link cannot be sent", async () => {
    supabase.auth.signInWithOtp.mockResolvedValue({
      data: {},
      error: { message: "Email rate limit exceeded" },
    });
    renderWithQuery(<LoginScreen />);

    await userEvent.type(screen.getByLabelText("Email"), "asha@example.test");
    await userEvent.click(screen.getByRole("button", { name: "Email me a sign-in link" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Email rate limit exceeded");
  });

  it("FR-ACC-1: rejects an invalid email before calling Supabase", async () => {
    renderWithQuery(<LoginScreen />);

    await userEvent.type(screen.getByLabelText("Email"), "not-an-email");
    await userEvent.click(screen.getByRole("button", { name: "Email me a sign-in link" }));

    expect(await screen.findByText("Enter a valid email address.")).toBeInTheDocument();
    await waitFor(() => expect(supabase.auth.signInWithOtp).not.toHaveBeenCalled());
  });
});
