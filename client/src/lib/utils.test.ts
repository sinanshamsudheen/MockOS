import { describe, expect, it } from "vitest";
import { cn } from "./utils";

describe("cn", () => {
  it("keeps a token font size and a token text colour together", () => {
    expect(cn("text-body-sm text-ink-muted")).toBe("text-body-sm text-ink-muted");
    expect(cn("text-caption", "text-agent-hr")).toBe("text-caption text-agent-hr");
  });

  it("still resolves real conflicts within one token scale", () => {
    expect(cn("text-display-md text-ink", "text-headline")).toBe("text-ink text-headline");
    expect(cn("p-lg", "p-sm")).toBe("p-sm");
    expect(cn("rounded-lg", "rounded-pill")).toBe("rounded-pill");
  });
});
