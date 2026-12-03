# XR (future)

Placeholder for the VR/AR entry points described in `docs/FRONTEND.md` §9. Nothing here is built yet.

When VR is scheduled, add here without changing the other scene files:

- `XrRoot.tsx`: wraps the boardroom in `@react-three/xr` `<XR store={xrStore}>`, created with `createXRStore()`.
- `EnterVrButton.tsx`: the entry control, rendered outside the canvas.
- `XrCameraRig.tsx`: replaces `CameraRig` while in an XR session. The headset owns the camera, so seats are placed relative to the XR origin.

Rules that keep this a drop-in:

1. Scene components read only from the Zustand stores (no network, no Pipecat).
2. `CameraRig.tsx` is the only camera controller. Swap it, don't branch inside it.
3. `NamePlate` is the only DOM overlay inside the scene (drei `Html`). It needs an XR-friendly alternative (for example a `Text` mesh).
4. Keep units in metres at real scale: table height 0.75 m, seated eye height 1.2 m (`config.ts`).
