import { describe, expect, it } from "vitest";
import { isProtectedPath } from "./proxy";

describe("route guard", () => {
  it("FR-ACC-1: (app) routes require a session; public routes do not", () => {
    for (const path of [
      "/dashboard",
      "/onboarding",
      "/interview/new",
      "/interview/abc",
      "/reports/abc/ghost",
      "/contribute",
      "/admin",
      "/settings",
    ]) {
      expect(isProtectedPath(path), path).toBe(true);
    }
    for (const path of ["/", "/login", "/auth/callback", "/share/token", "/dashboarding"]) {
      expect(isProtectedPath(path), path).toBe(false);
    }
  });
});
