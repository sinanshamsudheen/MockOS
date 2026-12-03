import { describe, expect, it } from "vitest";
import { highlightSpans } from "./highlightSpans";

describe("highlightSpans (FR-XRAY-2 inline filler highlights)", () => {
  it("FR-XRAY-2: marks filler offsets and keeps the rest as plain text", () => {
    const pieces = highlightSpans("Um, I think so", [{ start: 0, end: 2 }]);
    expect(pieces).toEqual([
      { text: "Um", filler: true },
      { text: ", I think so", filler: false },
    ]);
  });

  it("FR-XRAY-2: sorts unordered spans, drops overlaps and clamps out-of-range offsets", () => {
    const pieces = highlightSpans("like basically uh", [
      { start: 12, end: 99 },
      { start: 0, end: 4 },
      { start: 2, end: 3 },
    ]);
    expect(pieces.filter((p) => p.filler).map((p) => p.text)).toEqual(["like", "ly uh"]);
    expect(pieces.map((p) => p.text).join("")).toBe("like basically uh");
  });

  it("returns the whole text as plain when there are no spans", () => {
    expect(highlightSpans("clean answer", [])).toEqual([{ text: "clean answer", filler: false }]);
  });
});
