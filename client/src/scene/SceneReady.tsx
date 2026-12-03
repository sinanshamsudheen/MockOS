import { useEffect, useRef } from "react";

/**
 * Renders nothing; calls `onReady` once when it mounts. Placed inside the avatars' <Suspense>
 * boundary, it mounts only after every GLB has loaded — the "scene ready" half of the
 * RTVI `client.ready` signal (docs/API.md §3).
 */
export function SceneReady({ onReady }: { onReady?: () => void }) {
  const fired = useRef(false);
  useEffect(() => {
    if (fired.current) return;
    fired.current = true;
    onReady?.();
  }, [onReady]);
  return null;
}
