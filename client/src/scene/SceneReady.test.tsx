import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SceneReady } from "./SceneReady";

describe("SceneReady", () => {
  it("FR-UI-3: fires onReady exactly once when mounted (inside the avatars' Suspense boundary)", () => {
    const onReady = vi.fn();
    const { rerender } = render(<SceneReady onReady={onReady} />);
    expect(onReady).toHaveBeenCalledTimes(1);
    rerender(<SceneReady onReady={onReady} />);
    rerender(<SceneReady onReady={() => onReady()} />);
    expect(onReady).toHaveBeenCalledTimes(1);
  });
});
