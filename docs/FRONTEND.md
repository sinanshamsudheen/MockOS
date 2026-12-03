# Frontend

Next.js (App Router) + TypeScript on Cloudflare Workers. Structure and boundary rules: [REPO_STRUCTURE.md](REPO_STRUCTURE.md#5-frontend-layout).

## 1. Rendering strategy

| Route group | Rendering | Notes |
|---|---|---|
| `(marketing)` | Static / server components | Fast landing page |
| `(auth)` | Server + client | Supabase auth callback route handler |
| `(app)/dashboard`, `reports`, `onboarding` | Server shell + client data via TanStack Query | Auth-guarded by `src/proxy.ts` (Next 16 renamed `middleware` → `proxy`; Supabase session cookie via `@supabase/ssr`) |
| `(app)/interview/[sessionId]` | **Client-only** (`next/dynamic`, `ssr: false`) | WebGL, WebRTC, Web Audio |
| `share/[token]` | Server-rendered, public | No auth |

Deploy with **vinext** to Cloudflare Workers. Verified on setup (vinext 1.4, Next 16.5): `pnpm build` = `vite build` (vinext + `@cloudflare/vite-plugin` + `@tailwindcss/vite` in `vite.config.ts`), output `dist/`; `pnpm cf:deploy` = `vinext-cloudflare deploy --config dist/server/wrangler.json`; `pnpm dev` = `vite dev`. `next` stays installed for types/`next/*` APIs only. vinext supports `proxy.ts`. Keep `cacheComponents` off (partially implemented in vinext). Fallback if a needed feature breaks: `@opennextjs/cloudflare` (record in DECISIONS.md). Avoid Node-only APIs in `proxy.ts`.

Env (`NEXT_PUBLIC_*` only for public values, validated in `src/lib/env.ts`): `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_API_BASE_URL`, plus two dev/test switches: `NEXT_PUBLIC_API_MOCKING=enabled` (MSW in the browser with Kubb faker handlers + `src/mocks/scenarios/*`) and `NEXT_PUBLIC_VOICE_TRANSPORT=fake` (scripted fake Pipecat transport). Neither is a secret.

## 2. Data layer

- **Server state:** Kubb-generated TanStack Query hooks (`src/gen/api`; realtime types in `src/gen/realtime.ts`). The custom fetch client in `src/lib/http.ts` attaches `Authorization: Bearer <access_token>` from the Supabase session and maps problem+json errors to a typed `ApiError` with `code`.
- **Client state (Zustand):**

| Store | Fields | Updated by |
|---|---|---|
| `roomStore` | `agents: Record<AgentId, {pose, speaking}>`, `activeAgent`, `phase`, `phaseEndsAt`, `connection` | RTVI `agent.state`, `phase.change`, transport events |
| `audioStore` (transient) | `botAmplitude` (0–1) | AnalyserNode loop (not React state) |
| `transcriptStore` | `segments[]`, `partial` | RTVI transcription events |
| `metricsStore` | `confidence`, `clarity`, `technicalAccuracy`, history | RTVI `metrics.update` |
| `editorStore` | `problemId`, `language`, `source`, `lastResult`, `focused` | Editor + `code.result` |
| `noticeStore` | active banners | `session.notice` |

Per-frame values are read with `useXStore.getState()` inside `useFrame`; components subscribe with selectors only.

## 3. Voice client

```tsx
// features/voice/VoiceProvider.tsx (verified against @pipecat-ai/client-js 1.18, client-react 1.12,
// small-webrtc-transport 1.11)
const client = new PipecatClient({
  transport: env.NEXT_PUBLIC_VOICE_TRANSPORT === "fake"
    ? new FakeTransport()                                  // scripted RTVI + looping WebAudio bot track
    : new SmallWebRTCTransport({ iceServers }),            // iceServers from POST /sessions
  enableMic: true,
  enableCam: false,
  callbacks: {
    onServerMessage: (msg) => routeServerMessage(msg),     // agent.state, phase.change, ... (zod-validated)
    onUserInput / onBotOutput: …                           // captions (onUser/BotTranscript are deprecated)
    onBotStartedSpeaking, onBotStoppedSpeaking, onDisconnected: () => attemptReconnect(),
  },
});
// connect() resolves on RTVI bot-ready. A top-level `endpoint` would be the deprecated start-bot path.
await client.connect({ webrtcRequestParams: { endpoint: `${API}/api/v1/sessions/${id}/webrtc/offer`, headers } });
client.sendClientMessage("editor.focus", { focused: true });  // wire: data {t, d} (API.md §4.1)
```
ICE candidates are PATCHed by the transport to the same offer URL (snake_case keys). Provider/audio: `PipecatClientProvider`, `PipecatClientAudio`, `usePipecatClientMediaTrack` from `@pipecat-ai/client-react`.

- The mic check (`MicCheck`) requests the mic with `echoCancellation`, `noiseSuppression`, `autoGainControl` = true. In the room, `SmallWebRTCTransport` calls `getUserMedia({ audio: true })` and exposes no constraint option, so after connect the client enforces the three constraints with `MediaStreamTrack.applyConstraints` (`features/voice/micConstraints.ts`).
- **Mic check page** before the room: level meter, headphones recommendation, browser permission handling.
- Reconnect: on disconnect, retry connect with a new offer to the same session for up to 30 s, showing a banner.

## 4. Boardroom scene (`src/scene/`)

```
scene/
├── Boardroom.tsx        # <Canvas> root: camera, lights, table, avatars
├── Room.tsx             # environment (table GLB, walls), baked lighting where possible
├── Avatar.tsx           # one agent: GLB + animation mixer + morph targets
├── CameraRig.tsx        # 60° FOV, eases to frame active speaker over 300 ms
├── Lighting.tsx         # key light per seat; active 100 %, others 60 %
├── NamePlate.tsx        # drei <Html> label
├── config.ts            # seat positions, personas, pose→clip map, MORPH_MAP, MOUTH_SCALE, FACE_PRESETS
├── lipsync.ts, faces.ts, camera.ts, lightLevels.ts   # pure, unit-tested helpers
└── xr/                  # (later) XR entry, controllers — must not change other files
```

Rules:
- The scene **reads only from Zustand stores** — no network, no Pipecat imports. This keeps it reusable in XR and testable.
- Seats: three avatars on the far arc of a table; camera at candidate seat, slight downward tilt.
- Performance budget: 60 fps on a mid-range laptop iGPU; each avatar ≤ 30k triangles, textures ≤ 1024², total scene < 15 MB transferred. Use drei's `<PerformanceMonitor>` to drop DPR on slow devices.
- Lazy-load the scene and GLBs; show a loading state with progress (`useProgress`).

## 5. Avatars

**Source:** Avaturn (semi-realistic, selfie-based) → export GLB. One per agent: Technical Lead, HR Manager, Stress Tester.

**Day-1 verification (blocking):** export one avatar and inspect in gltf.report / Blender:
- Has a humanoid skeleton compatible with Mixamo retargeting.
- Has face morph targets covering at least: jaw/mouth open, brow raise, brow down/furrow, eye squint. (Names vary — ARKit-style `jawOpen`, `browInnerUp`, `browDownLeft/Right`, `eyeSquintLeft/Right` are expected.) Record actual names in `scene/config.ts` → `MORPH_MAP`.
- If blendshapes are missing on the free export, escalate before building more.

**Animations:** download from Mixamo (FBX, "without skin"), retarget/convert to GLB clips in Blender (or use a retargeting script), one file `animations.glb` with clips: `idle`, `thinking`, `skeptical`, `impressed`, `aggressive`, plus `talking_gesture_1..3` (optional, layered when speaking).

**Optimisation pipeline** (`client/scripts/optimize-avatars.sh`):
```bash
gltf-transform optimize in.glb out.glb --compress meshopt --texture-compress webp --texture-size 1024
```
Commit optimized GLBs to `client/public/avatars/` (we own the assets; no runtime dependency on Avaturn).

**Placeholders (current state):** until the Avaturn exports exist, `client/scripts/make-placeholder-avatars.mjs` generates low-poly `technical.glb`, `hr.glb`, `stress.glb` (with the real ARKit morph-target names) and `animations.glb` (clips `idle`, `thinking`, `skeptical`, `impressed`, `aggressive`). To swap in real avatars, follow `client/public/avatars/README.md`: export, retarget the Mixamo clips to the same names, run `scripts/optimize-avatars.sh`, update `MORPH_MAP` if names differ; `src/scene/assets.test.ts` enforces names and a per-file size budget. `engaged`/`concerned` reuse the `idle`/`thinking` clips with their own face presets (`scene/config.ts`).

**Pose transitions:** `useAnimations` + `action.crossFadeTo(next, 0.2)` (200 ms). Face presets per pose blend morph targets over 200 ms:

| Pose | Face preset |
|---|---|
| idle | neutral |
| thinking | slight brow raise (eyes up-left / jaw forward need morphs not yet in `MORPH_MAP`) |
| skeptical | brow furrow 0.5, slight squint |
| impressed | brow raise 0.6, slight smile |
| aggressive | brow furrow 0.9, squint 0.6 |
| engaged (HR) | slight smile, brow raise 0.2 |
| concerned (HR) | inner brow raise 0.5 |

Idle realism: procedural blinking (random 2–6 s), subtle head look-at toward the candidate camera, breathing via idle clip.

## 6. Lip-sync

MVP: **state-clamped amplitude**.

```ts
// scene/config.ts
export const MOUTH_SCALE: Record<Pose, number> = {
  idle: 1.0, engaged: 1.0, concerned: 0.8,
  thinking: 0.6, skeptical: 0.4, impressed: 0.7, aggressive: 0.3,
};

// features/voice/useBotAmplitude.ts — AnalyserNode on the remote bot audio track
// computes RMS each animation frame → audioStore.botAmplitude (smoothed, attack 30 ms / release 80 ms)

// scene/Avatar.tsx, inside useFrame:
const { activeAgent, agents } = useRoomStore.getState();
if (agentId === activeAgent && agents[agentId].speaking) {
  const amp = useAudioStore.getState().botAmplitude;
  setMorph(MORPH_MAP.jawOpen, clamp(amp * MOUTH_SCALE[agents[agentId].pose], 0, 1));
} else {
  setMorph(MORPH_MAP.jawOpen, damp(current, 0));
}
```
Only the active speaker's mouth moves. Pose-scaled amplitude keeps a skeptical/aggressive avatar's mouth tight.

Phase 4 stretch: viseme lip-sync from TTS word/phoneme timestamps (Cartesia timestamps → phoneme → 15 OVR visemes). Keep `Avatar.tsx` behind a `LipSyncDriver` interface so the driver can be swapped.

## 7. Room UI (2D overlay)

- Top: phase indicator + timer.
- Right sidebar: Live Metrics (shadcn radial gauges: Confidence, Clarity, Technical Accuracy), collapsible.
- Bottom: captions (last 2 lines, speaker-colored), mic state, "Repeat question", "End interview".
- The live room is full-viewport: `AppShell` renders it without the top nav or page padding (`/interview/<id>`, not `/interview/new`), so the controls stay above the fold.
- Coding phase: Monaco panel slides in from the left (40 % width); scene stays visible. Language picker, Run, Submit, results list with failing test names. Closing the panel keeps the problem; an "Open code editor" control reopens it while the problem is current.
- Banners: `sonner` toasts for `session.notice`; persistent banner for degraded modes.
- `tts.fallback`: speak text via `window.speechSynthesis`, drive lip-sync from a fake envelope.

## 8. Reports & Ghost Mode

- **X-Ray** (`features/evaluation/xray/`): summary card, metric tiles, radar (shadcn chart/Recharts `RadarChart`) vs. company baseline, Moment of Loss card, annotated transcript (green/yellow/red left border; filler words highlighted inline).
- **Ghost Mode** (`features/evaluation/ghost/`): vertical timeline; transcript segments in order; thought bubbles anchored at `t_ms` beside the speaking agent's lane (3 lanes + evaluator lane). Filter chips per agent; "Jump to Moment of Loss". Optional mini 3D view that poses avatars at the selected timestamp (reuses `scene/` via a replay store — stretch).
- Report pages poll `GET /reports/{id}` every 2 s while `status != ready` (TanStack Query `refetchInterval`).

## 9. VR readiness

VR is not in Phases 1–3, but these rules keep it a drop-in later:
1. `scene/` depends only on stores (no DOM overlays inside scene components except `NamePlate` via drei `Html`, which gets an XR alternative later).
2. Camera control is isolated in `CameraRig.tsx`; in XR the headset owns the camera, so CameraRig becomes a no-op and seats are positioned relative to the XR origin.
3. All interactions available in 2D overlay must also be possible by voice ("I'd like to end the interview", "repeat that").
4. Keep scene units in meters, real-world scale (table height ~0.75 m, seated eye height ~1.2 m).
5. Later: wrap with `@react-three/xr` `<XR store={xrStore}>`, add `xr/EnterVRButton`, controller-ray UI for the code editor (or disable coding round in VR).

## 10. Accessibility

- Captions on by default.
- All 2D controls keyboard accessible; shadcn/Radix gives focus management.
- Respect `prefers-reduced-motion`: disable camera easing and idle sway.
- Color is never the only signal in reports (icons + labels with green/yellow/red).
