import { defineConfig, devices } from "@playwright/test";

const PORT = 3100;
const SUPABASE_PORT = 54329;

// E2E smoke (docs/TESTING.md): mocked login → dashboard → Focus session (fake transport)
// → boardroom → end → report. No backend: MSW serves Kubb faker/scenario data in the browser.
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: "retain-on-failure",
    permissions: ["microphone"],
    launchOptions: {
      args: [
        "--use-fake-ui-for-media-stream",
        "--use-fake-device-for-media-stream",
        "--autoplay-policy=no-user-gesture-required",
        "--use-angle=swiftshader",
        "--enable-unsafe-swiftshader",
        "--ignore-gpu-blocklist",
      ],
    },
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "node e2e/mock-supabase.mjs",
      url: `http://localhost:${SUPABASE_PORT}/health`,
      env: { MOCK_SUPABASE_PORT: String(SUPABASE_PORT) },
      reuseExistingServer: !process.env.CI,
    },
    {
      command: `pnpm exec vite dev --port ${PORT} --strictPort`,
      url: `http://localhost:${PORT}/`,
      timeout: 180_000,
      reuseExistingServer: !process.env.CI,
      env: {
        NEXT_PUBLIC_SUPABASE_URL: `http://localhost:${SUPABASE_PORT}`,
        NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY: "e2e-publishable-key",
        NEXT_PUBLIC_API_BASE_URL: "http://localhost:8000",
        NEXT_PUBLIC_API_MOCKING: "enabled",
        NEXT_PUBLIC_VOICE_TRANSPORT: "fake",
      },
    },
  ],
});
