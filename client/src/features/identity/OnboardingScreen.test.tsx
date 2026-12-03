import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  identityUpdateConsentHandler,
  identityUpdateConsentHandlerResponse200,
  identityUpdateProfileHandler,
  identityUpdateProfileHandlerResponse200,
  identityUploadResumeHandler,
  identityUploadResumeHandlerResponse202,
  interviewListModesHandler,
} from "@/gen/api/handlers";
import { createCompanyInfo } from "@/gen/api/mocks/createCompanyInfo";
import { createConsentResponse } from "@/gen/api/mocks/createConsentResponse";
import { createModesResponse } from "@/gen/api/mocks/createModesResponse";
import { createResumeUploadResponse } from "@/gen/api/mocks/createResumeUploadResponse";
import { env } from "@/lib/env";
import { server } from "@/mocks/node";
import { buildMe } from "@/mocks/scenarios/identity";
import { renderWithQuery } from "@/test/render";
import { CORPUS_CONSENT_TEXT } from "./consent";
import { OnboardingScreen } from "./OnboardingScreen";

// Radix Checkbox/Switch measure with ResizeObserver, which jsdom does not provide.
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
} as unknown as typeof ResizeObserver;

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const opts = { baseURL: env.NEXT_PUBLIC_API_BASE_URL };
const modes = createModesResponse({
  branches: ["cs", "ece", "mech", "other"],
  companies: [
    createCompanyInfo({
      slug: "northwind-labs",
      name: "Northwind Labs",
      branches: ["cs"],
      tracks: [],
    }),
    createCompanyInfo({
      slug: "contoso-mobility",
      name: "Contoso Mobility",
      branches: ["cs"],
      tracks: [],
    }),
  ],
  modes: [],
});

type Captured = {
  profile: unknown[];
  consent: unknown[];
  resumeContentTypes: string[];
};

function captureRequests(): Captured {
  const captured: Captured = { profile: [], consent: [], resumeContentTypes: [] };
  server.use(
    interviewListModesHandler(modes, opts),
    identityUpdateProfileHandler(async ({ request }) => {
      captured.profile.push(await request.json());
      return identityUpdateProfileHandlerResponse200(buildMe());
    }, opts),
    identityUpdateConsentHandler(async ({ request }) => {
      captured.consent.push(await request.json());
      return identityUpdateConsentHandlerResponse200(
        createConsentResponse({ corpus_consent: false }),
      );
    }, opts),
    identityUploadResumeHandler(({ request }) => {
      captured.resumeContentTypes.push(request.headers.get("content-type") ?? "");
      return identityUploadResumeHandlerResponse202(
        createResumeUploadResponse({ parse_status: "pending" }),
      );
    }, opts),
  );
  return captured;
}

async function fillRequiredFields() {
  await userEvent.type(screen.getByLabelText("Full name"), "Asha");
  await userEvent.click(screen.getByRole("radio", { name: "CS" }));
  await userEvent.click(screen.getByRole("checkbox", { name: "I confirm I am 18 or older." }));
}

describe("OnboardingScreen", () => {
  beforeEach(() => {
    router.push.mockClear();
    router.replace.mockClear();
  });

  it("FR-ACC-2: name, branch and 18+ confirmation are required", async () => {
    const captured = captureRequests();
    renderWithQuery(<OnboardingScreen />);

    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));

    expect(await screen.findByText("Enter your name.")).toBeInTheDocument();
    expect(screen.getByText("You must be 18 or older to use MockOS.")).toBeInTheDocument();
    expect(captured.profile).toHaveLength(0);
    expect(router.push).not.toHaveBeenCalled();
  });

  it("FR-ACC-2: submits the profile with confirm_adult and selected target companies", async () => {
    const captured = captureRequests();
    renderWithQuery(<OnboardingScreen />);

    await fillRequiredFields();
    await userEvent.type(screen.getByLabelText(/Graduation year/), "2027");
    await userEvent.click(await screen.findByRole("checkbox", { name: "Northwind Labs" }));
    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));

    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/dashboard"));
    expect(captured.profile).toEqual([
      {
        full_name: "Asha",
        branch: "cs",
        college: null,
        graduation_year: 2027,
        target_companies: ["northwind-labs"],
        confirm_adult: true,
      },
    ]);
  });

  it("FR-ACC-3: corpus consent is a separate switch that defaults to off", async () => {
    const captured = captureRequests();
    renderWithQuery(<OnboardingScreen />);

    const consent = screen.getByRole("switch", { name: CORPUS_CONSENT_TEXT });
    expect(consent).toHaveAttribute("aria-checked", "false");
    expect(screen.getByRole("checkbox", { name: "I confirm I am 18 or older." })).not.toBe(consent);

    await fillRequiredFields();
    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));

    await waitFor(() => expect(captured.consent).toEqual([{ corpus_consent: false }]));
  });

  it("FR-ACC-3: turning consent on sends PUT /me/consent with corpus_consent true", async () => {
    const captured = captureRequests();
    renderWithQuery(<OnboardingScreen />);

    await fillRequiredFields();
    await userEvent.click(screen.getByRole("switch", { name: CORPUS_CONSENT_TEXT }));
    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));

    await waitFor(() => expect(captured.consent).toEqual([{ corpus_consent: true }]));
  });

  it("FR-ACC-4: rejects a non-PDF resume before uploading", async () => {
    const captured = captureRequests();
    renderWithQuery(<OnboardingScreen />);

    await fillRequiredFields();
    const text = new File(["plain text"], "resume.txt", { type: "text/plain" });
    await userEvent.upload(screen.getByLabelText(/Resume/), text, { applyAccept: false });
    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));

    expect(await screen.findByText("The resume must be a PDF.")).toBeInTheDocument();
    expect(captured.resumeContentTypes).toHaveLength(0);
    expect(captured.profile).toHaveLength(0);
  });

  it("FR-ACC-4: rejects a resume over 2 MB before uploading", async () => {
    const captured = captureRequests();
    renderWithQuery(<OnboardingScreen />);

    await fillRequiredFields();
    const big = new File([new Uint8Array(2 * 1024 * 1024 + 1)], "big.pdf", {
      type: "application/pdf",
    });
    await userEvent.upload(screen.getByLabelText(/Resume/), big);
    await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));

    expect(await screen.findByText("The resume must be 2 MB or smaller.")).toBeInTheDocument();
    expect(captured.resumeContentTypes).toHaveLength(0);
  });

  it("FR-ACC-4: uploads a valid PDF as multipart and then continues to the dashboard", async () => {
    const captured = captureRequests();
    // jsdom's FormData/File do not survive Node's fetch (content-length mismatch), so the
    // multipart request is inspected at the fetch boundary; every other call goes through MSW.
    const passThrough = globalThis.fetch;
    const uploads: FormData[] = [];
    const spy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = input instanceof Request ? input.url : String(input);
      if (url.endsWith("/api/v1/me/resume") && init?.body instanceof FormData) {
        uploads.push(init.body);
        return new Response(JSON.stringify({ resume_id: "r1", parse_status: "pending" }), {
          status: 202,
          headers: { "Content-Type": "application/json" },
        });
      }
      return passThrough(input, init);
    });

    try {
      renderWithQuery(<OnboardingScreen />);
      await fillRequiredFields();
      const pdf = new File(["%PDF-1.4"], "resume.pdf", { type: "application/pdf" });
      await userEvent.upload(screen.getByLabelText(/Resume/), pdf);
      await userEvent.click(screen.getByRole("button", { name: "Save and continue" }));

      await waitFor(() => expect(router.push).toHaveBeenCalledWith("/dashboard"));
      expect(uploads).toHaveLength(1);
      expect(uploads[0]?.get("file")).toMatchObject({ name: "resume.pdf" });
      expect(captured.resumeContentTypes).toHaveLength(0);
    } finally {
      spy.mockRestore();
    }
  });
});
