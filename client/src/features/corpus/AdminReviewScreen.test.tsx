import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  corpusDecideContributionHandler,
  corpusDecideContributionHandlerResponse200,
  corpusListReviewContributionsHandler,
  corpusListReviewContributionsHandlerResponse403,
  corpusUpdateQuestionHandler,
  corpusUpdateQuestionHandlerResponse200,
  identityGetMeHandler,
} from "@/gen/api/handlers";
import { createAdminContribution } from "@/gen/api/mocks/createAdminContribution";
import { createProblem } from "@/gen/api/mocks/createProblem";
import { createQuestion } from "@/gen/api/mocks/createQuestion";
import { env } from "@/lib/env";
import { server } from "@/mocks/node";
import { buildMe } from "@/mocks/scenarios/identity";
import { renderWithQuery } from "@/test/render";
import { AdminReviewScreen } from "./AdminReviewScreen";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }) }));

const opts = { baseURL: env.NEXT_PUBLIC_API_BASE_URL };
const REVIEW_A = "00000000-0000-4000-8000-0000000000c2";

function adminMe() {
  const base = buildMe();
  return buildMe({
    profile: base.profile === null ? null : { ...base.profile, is_admin: true },
  });
}

describe("AdminReviewScreen", () => {
  beforeEach(() => {
    server.use(identityGetMeHandler(buildMe(), opts));
  });

  it("FR-ADM-1: non-admins see an admins-only state", async () => {
    renderWithQuery(<AdminReviewScreen />);

    expect(
      await screen.findByText("Admins only. Ask an existing admin to grant you access."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Admin review" })).not.toBeInTheDocument();
  });

  it("FR-ADM-1: the API 403 on the queue also shows the admins-only state", async () => {
    server.use(
      identityGetMeHandler(adminMe(), opts),
      corpusListReviewContributionsHandler(
        () =>
          corpusListReviewContributionsHandlerResponse403(
            createProblem({ code: "forbidden", status: 403, title: "Admins only" }),
          ),
        opts,
      ),
    );
    renderWithQuery(<AdminReviewScreen />);

    expect(
      await screen.findByText("Admins only. Ask an existing admin to grant you access."),
    ).toBeInTheDocument();
  });

  it("FR-ADM-1: an admin accepts a queued contribution", async () => {
    const decisions: { id: string | undefined; decision: string }[] = [];
    server.use(
      identityGetMeHandler(adminMe(), opts),
      corpusDecideContributionHandler(async ({ params, request }) => {
        const body = await request.json();
        decisions.push({ id: params.contribution_id, decision: body.decision });
        return corpusDecideContributionHandlerResponse200(
          createAdminContribution({
            contribution_id: params.contribution_id ?? "",
            status: "accepted",
          }),
        );
      }, opts),
    );
    renderWithQuery(<AdminReviewScreen />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Accept contribution from northwind-labs" }),
    );

    await waitFor(() => expect(decisions).toEqual([{ id: REVIEW_A, decision: "accept" }]));
  });

  it("FR-ADM-1: an admin rejects a queued contribution", async () => {
    const decisions: { id: string | undefined; decision: string }[] = [];
    server.use(
      identityGetMeHandler(adminMe(), opts),
      corpusDecideContributionHandler(async ({ params, request }) => {
        const body = await request.json();
        decisions.push({ id: params.contribution_id, decision: body.decision });
        return corpusDecideContributionHandlerResponse200(
          createAdminContribution({
            contribution_id: params.contribution_id ?? "",
            status: "rejected",
          }),
        );
      }, opts),
    );
    renderWithQuery(<AdminReviewScreen />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Reject contribution from contoso-mobility" }),
    );

    await waitFor(() =>
      expect(decisions).toEqual([
        { id: "00000000-0000-4000-8000-0000000000c3", decision: "reject" },
      ]),
    );
  });

  it("FR-ADM-1: editing a question sends the full update with the new text", async () => {
    const bodies: unknown[] = [];
    server.use(
      identityGetMeHandler(adminMe(), opts),
      corpusUpdateQuestionHandler(async ({ params, request }) => {
        bodies.push(await request.json());
        return corpusUpdateQuestionHandlerResponse200(
          createQuestion({ id: params.question_id ?? "", prompt: "Updated prompt text" }),
        );
      }, opts),
    );
    renderWithQuery(<AdminReviewScreen />);

    const row = (await screen.findByText("linked lists")).closest("tr");
    expect(row).not.toBeNull();
    await userEvent.click(within(row as HTMLElement).getByRole("button", { name: "Edit" }));
    const editor = screen.getByLabelText("Question text for linked lists");
    await userEvent.clear(editor);
    await userEvent.type(editor, "Updated prompt text");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      prompt: "Updated prompt text",
      topic: "linked lists",
      difficulty: "medium",
      verified: true,
      round_type: "technical",
    });
  });
});
