import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  corpusCreateContributionHandler,
  corpusCreateContributionHandlerResponse201,
  interviewListModesHandler,
} from "@/gen/api/handlers";
import { createCompanyInfo } from "@/gen/api/mocks/createCompanyInfo";
import { createContributionResponse } from "@/gen/api/mocks/createContributionResponse";
import { createModesResponse } from "@/gen/api/mocks/createModesResponse";
import { env } from "@/lib/env";
import { server } from "@/mocks/node";
import { renderWithQuery } from "@/test/render";
import { ContributeScreen } from "./ContributeScreen";

const opts = { baseURL: env.NEXT_PUBLIC_API_BASE_URL };
const RAW_TEXT =
  "Round 1 was a 45 minute DSA round: reverse a linked list, then discuss complexity.";

const modes = createModesResponse({
  branches: ["cs"],
  companies: [
    createCompanyInfo({
      slug: "northwind-labs",
      name: "Northwind Labs",
      branches: ["cs"],
      tracks: [],
    }),
  ],
  modes: [],
});

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }) }));

async function fillAndSubmit(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByRole("option", { name: "Northwind Labs" });
  await user.selectOptions(screen.getByLabelText("Company"), "northwind-labs");
  await user.type(screen.getByLabelText("Round"), "Technical 1");
  await user.type(screen.getByLabelText("Questions you remember"), RAW_TEXT);
  await user.click(screen.getByRole("button", { name: "Submit contribution" }));
}

describe("ContributeScreen", () => {
  beforeEach(() => {
    server.use(interviewListModesHandler(modes, opts));
  });

  it("FR-CORP-4: an accepted contribution shows the gift code with a copy button", async () => {
    const user = userEvent.setup();
    renderWithQuery(<ContributeScreen />);

    await fillAndSubmit(user);

    expect(await screen.findByText("Thanks. Your contribution was accepted.")).toBeInTheDocument();
    expect(screen.getByText("GIFT-2WK-MOCK")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Copy gift code" }));
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("FR-CORP-4: a contribution sent to manual review shows the queued status and no gift code", async () => {
    server.use(
      corpusCreateContributionHandler(
        createContributionResponse({ gift_code: null, status: "needs_review", feedback: null }),
        opts,
      ),
    );
    const user = userEvent.setup();
    renderWithQuery(<ContributeScreen />);

    await fillAndSubmit(user);

    expect(
      await screen.findByText("Thanks. A reviewer will look at this before it is published."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Gift code for a junior/)).not.toBeInTheDocument();
  });

  it("FR-CORP-4: a short contribution is rejected by validation before submitting", async () => {
    const bodies: unknown[] = [];
    server.use(
      corpusCreateContributionHandler(async ({ request }) => {
        bodies.push(await request.json());
        return corpusCreateContributionHandlerResponse201(createContributionResponse());
      }, opts),
    );
    const user = userEvent.setup();
    renderWithQuery(<ContributeScreen />);

    await screen.findByRole("option", { name: "Northwind Labs" });
    await user.selectOptions(screen.getByLabelText("Company"), "northwind-labs");
    await user.type(screen.getByLabelText("Round"), "Technical 1");
    await user.type(screen.getByLabelText("Questions you remember"), "too short");
    await user.click(screen.getByRole("button", { name: "Submit contribution" }));

    expect(
      await screen.findByText("Add at least 20 characters so the review has enough detail."),
    ).toBeInTheDocument();
    expect(bodies).toHaveLength(0);
  });
});
