import { expect, test } from "@playwright/test";

// Mirrors src/mocks/fixtures.ts (MSW scenario returns this id from POST /sessions).
const MOCK_SESSION_ID = "00000000-0000-4000-8000-0000000000a1";

test("smoke: login → dashboard → Focus session → boardroom → end → report", async ({ page }) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));
  // Route guard: unauthenticated users are sent to /login.
  await page.goto("/dashboard");
  await expect(page).toHaveURL(/\/login\?next=%2Fdashboard/);

  // Mocked login: Google OAuth → mock GoTrue authorize → /auth/callback (PKCE exchange) → dashboard.
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();

  // Start a Focus session.
  await page.getByRole("link", { name: "Start an interview" }).click();
  await expect(page).toHaveURL(/\/interview\/new$/);
  await page.getByRole("radio", { name: "Focus" }).click();
  await page.getByRole("button", { name: "Continue to mic check" }).click();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/interview/${MOCK_SESSION_ID}$`));

  // Boardroom: captions from the fake transport (the first line is only on screen until ~7 s,
  // so assert it before waiting on the GLB-loaded name plates), then three avatars.
  await expect(page.getByTestId("boardroom")).toBeVisible();
  const captions = page.getByTestId("captions");
  await expect(captions).toContainText("Welcome to the boardroom.");
  await expect(captions).toContainText("Could I clarify the input constraints first?");
  // The live room is full-viewport: its controls must be reachable without scrolling.
  await expect(page.getByRole("button", { name: "End interview" })).toBeInViewport();
  // Three avatars: all three GLB models loaded and mounted in the scene, each with its name plate.
  await expect(page.getByTestId("boardroom")).toHaveAttribute("data-avatars-loaded", "3", {
    timeout: 30_000,
  });
  await expect(page.locator('[data-testid^="name-plate-"]')).toHaveCount(3);

  // Coding phase: RTVI code.open (~10 s into the script) opens the self-hosted Monaco editor.
  await expect(page.getByRole("region", { name: "Problem statement" })).toBeVisible({
    timeout: 30_000,
  });
  await expect(page.locator(".monaco-editor").first()).toBeVisible({ timeout: 30_000 });
  expect(pageErrors, pageErrors.join("\n")).toEqual([]);

  // End → report renders from mocks.
  await page.getByRole("button", { name: "End interview" }).click();
  await expect(page).toHaveURL(new RegExp(`/reports/${MOCK_SESSION_ID}$`));
  await expect(page.getByTestId("xray-report")).toBeVisible();
  await expect(page.getByRole("heading", { name: "X-Ray report" })).toBeVisible();
});
