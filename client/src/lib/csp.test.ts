import { describe, expect, it } from "vitest";
import { buildCsp, securityHeaders } from "./csp";

const origins = { supabaseUrl: "https://abc.supabase.co", apiBaseUrl: "https://api.mockos.dev/x" };

describe("security headers (SECURITY.md §6)", () => {
  it("allows only self, Supabase and the API origin for network access", () => {
    const csp = buildCsp(origins);
    expect(csp).toContain(
      "connect-src 'self' https://abc.supabase.co wss://abc.supabase.co https://api.mockos.dev",
    );
    expect(csp).toContain("default-src 'self'");
    expect(csp).not.toMatch(/cdn\.|jsdelivr|unpkg|\*/);
  });

  it("forbids framing and allows blob: for workers and media", () => {
    const csp = buildCsp(origins);
    expect(csp).toContain("frame-ancestors 'none'");
    expect(csp).toContain("worker-src 'self' blob:");
    expect(csp).toContain("media-src 'self' blob: mediastream:");
    expect(securityHeaders(origins)["X-Frame-Options"]).toBe("DENY");
  });
});
