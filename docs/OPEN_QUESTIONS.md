# Open Questions

Decisions that need a human. Each entry records the simplest choice implemented so work could continue.

| # | Question | Implemented for now | Owner |
|---|---|---|---|
| OQ-1 | What is "default access"? PRD says gift codes give time-boxed access, DATABASE says `access_until` null = default access. | `access_until IS NULL` → allowed (default access); `access_until` in the past → `403 access_expired`. Redeeming extends from `max(now, access_until)`. | Product |
| OQ-2 | Initial LLM/TTS model names (ADR-014 says pick by TTFT benchmark). | Defaults in `shared/config.py`: `LLM_MODEL_SPOKEN=gpt-4.1-mini`, `LLM_MODEL_FAST=gpt-4.1-mini`, `LLM_MODEL_REPORT=gpt-4.1`, `CARTESIA_MODEL=sonic-2` (override via env). Replace after the Phase 1 benchmark. | Dev A |
| OQ-3 | Branch name: the task brief says `feat/backend`; the worktree branch is `sinanshamsudheen/build-mockos-backend-server`. | Work committed on the worktree branch. Rename/PR as preferred. | Team |
| OQ-F1 | Frontend branch: brief says `feat/frontend` / `feat/backend`; the worktree was created on `sinanshamsudheen/build-mockos-frontend-client`. | **Resolved:** `feat/backend` now exists (backend worktree) and the contract is synced with `git checkout feat/backend -- server/openapi.json server/schemas/realtime.json` (no diff at 35b0208); local `feat/frontend` points at the frontend tip. | Team |
| OQ-F2 | Brand accent. DESIGN.md is a reference system whose lavender accent we must not reuse. | **Resolved (approved by the user, 2026-12-03):** MockOS "signal cyan" `#3bb4f2` (hover `#6ccaf7`, focus `#2a9fdc`, dark text on accent for contrast). Change in `client/src/app/globals.css` + `client/src/lib/tokens.ts` only. | Design |
| OQ-F3 | DESIGN.md has no warning/danger or per-agent colours, but reports (green/yellow/red), notices and speaker-coloured captions need them. | **Resolved (approved by the user, 2026-12-03):** Added `warning #d6a21e`, `danger #e5484d` and agent tags (technical = accent, hr `#b59cf0`, stress `#f0904a`) as tokens (DESIGN.md §Known Gaps allows product-surface tag colours). | Design |
| OQ-F4 | Fonts: reference faces are proprietary. | **Resolved (approved by the user, 2026-12-03):** Inter Variable (sans) + Geist Mono Variable (mono), self-hosted via `@fontsource-variable/*` (no runtime Google Fonts request). | Design |
| OQ-F5 | Light mode. | **Resolved (approved by the user, 2026-12-03):** Dark only (DESIGN.md: "Don't ship a light-mode page"). | Design |
| OQ-F6 | In-room mic constraints: Pipecat's SmallWebRTCTransport (1.11) calls `getUserMedia({audio:true})` with no constraint option. | **Resolved:** after connect the client calls `track.applyConstraints({echoCancellation, noiseSuppression, autoGainControl: true})` on the local mic track (`features/voice/micConstraints.ts`). | Dev |
| OQ-F7 | Shared report shows the candidate's first name (contract: "no PII beyond first name"). First name is still personal data under DPDP. | **Resolved (approved by the user, 2026-12-03):** Show first name, as the contract specifies. | Product / Security |
| OQ-F8 | Share page rendering when the API is mocked in the browser (MSW) and the server cannot reach an API. | **Resolved:** `share/[token]` is server-rendered via the generated client function (`loadSharedReport`); only when `NEXT_PUBLIC_API_MOCKING=enabled` (dev/e2e) does it fetch the same view client-side. | Dev |
| OQ-F9 | Avatars: Avaturn exports are not in the repo yet. | Script-generated placeholder GLBs with the real morph/clip names (`client/public/avatars/README.md` documents the swap). | Design |
