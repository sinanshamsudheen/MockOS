import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  identityGetMeHandler,
  identityRedeemGiftCodeHandler,
  identityRedeemGiftCodeHandlerResponse200,
} from "@/gen/api/handlers";
import { env } from "@/lib/env";
import { MOCK_SESSION_ID } from "@/mocks/fixtures";
import { server } from "@/mocks/node";
import { buildMe } from "@/mocks/scenarios/identity";
import { renderWithQuery } from "@/test/render";
import { DashboardScreen } from "./DashboardScreen";

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

const opts = { baseURL: env.NEXT_PUBLIC_API_BASE_URL };

describe("DashboardScreen", () => {
  beforeEach(() => {
    router.replace.mockClear();
  });

  it("Dashboard: redirects to /onboarding when onboarding is incomplete", async () => {
    server.use(identityGetMeHandler(buildMe({ onboarding_complete: false }), opts));
    renderWithQuery(<DashboardScreen />);

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/onboarding"));
    expect(screen.queryByRole("heading", { name: "Dashboard" })).not.toBeInTheDocument();
  });

  it("Dashboard: shows the greeting, the start CTA and the contribution banner", async () => {
    renderWithQuery(<DashboardScreen />);

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect(screen.getByText("Welcome back, Asha.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Start an interview" })).toHaveAttribute(
      "href",
      "/interview/new",
    );
    expect(
      screen.getByText(
        "Just had a real interview? Upload the questions you remember. Gift 2 weeks of Full Panel to a junior.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Contribute questions" })).toHaveAttribute(
      "href",
      "/contribute",
    );
  });

  it("Dashboard: lists recent sessions and links ready ones to report and ghost views", async () => {
    renderWithQuery(<DashboardScreen />);

    expect(await screen.findByText("Report ready")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View report" })).toHaveAttribute(
      "href",
      `/reports/${MOCK_SESSION_ID}`,
    );
    expect(screen.getByRole("link", { name: "Ghost Mode" })).toHaveAttribute(
      "href",
      `/reports/${MOCK_SESSION_ID}/ghost`,
    );
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });

  it("Dashboard: redeeming a gift code shows the extended access date", async () => {
    const bodies: unknown[] = [];
    server.use(
      identityRedeemGiftCodeHandler(async ({ request }) => {
        bodies.push(await request.json());
        return identityRedeemGiftCodeHandlerResponse200({
          access_until: "2027-12-31T00:00:00.000Z",
        });
      }, opts),
    );
    renderWithQuery(<DashboardScreen />);

    await userEvent.type(await screen.findByLabelText("Have a gift code?"), "GIFT-2WK-MOCK");
    await userEvent.click(screen.getByRole("button", { name: "Redeem code" }));

    expect(await screen.findByText("Access extended until 31 Dec 2027.")).toBeInTheDocument();
    expect(bodies).toEqual([{ code: "GIFT-2WK-MOCK" }]);
  });
});
