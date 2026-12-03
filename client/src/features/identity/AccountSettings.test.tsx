import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  identityDeleteAccountHandler,
  identityDeleteAccountHandlerResponse204,
  identityGetMeHandler,
  identityGetResumeHandler,
  identityUpdateConsentHandler,
  identityUpdateConsentHandlerResponse200,
} from "@/gen/api/handlers";
import { createConsentResponse } from "@/gen/api/mocks/createConsentResponse";
import { createProblem } from "@/gen/api/mocks/createProblem";
import { env } from "@/lib/env";
import { server } from "@/mocks/node";
import { buildMe } from "@/mocks/scenarios/identity";
import { renderWithQuery } from "@/test/render";
import { AccountSettings } from "./AccountSettings";
import { CORPUS_CONSENT_TEXT } from "./consent";

// Radix Checkbox/Switch measure with ResizeObserver, which jsdom does not provide.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
} as unknown as typeof ResizeObserver;

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const supabase = vi.hoisted(() => ({ auth: { signOut: vi.fn() } }));
vi.mock("@/lib/supabase/client", () => ({ getSupabaseBrowserClient: () => supabase }));

const opts = { baseURL: env.NEXT_PUBLIC_API_BASE_URL };

describe("AccountSettings", () => {
  beforeEach(() => {
    router.push.mockClear();
    supabase.auth.signOut.mockReset().mockResolvedValue({ error: null });
  });

  it("FR-ACC-3: turning consent off sends PUT /me/consent with corpus_consent false", async () => {
    const bodies: unknown[] = [];
    server.use(
      identityUpdateConsentHandler(async ({ request }) => {
        bodies.push(await request.json());
        return identityUpdateConsentHandlerResponse200(
          createConsentResponse({ corpus_consent: false }),
        );
      }, opts),
    );
    const base = buildMe();
    server.use(
      identityGetMeHandler(
        buildMe({
          profile: base.profile === null ? null : { ...base.profile, corpus_consent: true },
        }),
        opts,
      ),
    );
    renderWithQuery(<AccountSettings />);

    const consent = await screen.findByRole("switch", { name: CORPUS_CONSENT_TEXT });
    expect(consent).toHaveAttribute("aria-checked", "true");
    await userEvent.click(consent);

    await waitFor(() => expect(bodies).toEqual([{ corpus_consent: false }]));
  });

  it("FR-ACC-5: account deletion stays disabled until DELETE is typed, then signs out", async () => {
    const bodies: unknown[] = [];
    server.use(
      identityDeleteAccountHandler(async ({ request }) => {
        bodies.push(await request.json());
        return identityDeleteAccountHandlerResponse204();
      }, opts),
    );
    renderWithQuery(<AccountSettings />);

    const button = await screen.findByRole("button", { name: "Delete my account" });
    const input = screen.getByLabelText("Type DELETE to confirm");
    expect(button).toBeDisabled();

    await userEvent.type(input, "delete");
    expect(button).toBeDisabled();

    await userEvent.clear(input);
    await userEvent.type(input, "DELETE");
    expect(button).toBeEnabled();

    await userEvent.click(button);

    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/"));
    expect(bodies).toEqual([{ confirm: "DELETE" }]);
    expect(supabase.auth.signOut).toHaveBeenCalled();
  });

  it("FR-ACC-4: shows that no resume is uploaded when GET /me/resume returns 404", async () => {
    server.use(
      identityGetResumeHandler(
        () =>
          HttpResponse.json(createProblem({ code: "not_found", status: 404, title: "No resume" }), {
            status: 404,
          }),
        opts,
      ),
    );
    renderWithQuery(<AccountSettings />);

    expect(await screen.findByText("No resume uploaded.")).toBeInTheDocument();
  });
});
