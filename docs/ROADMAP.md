# Roadmap (8 months, 2 developers)

Start: December 2026. Each phase ends with a **hard gate**. No work from a later phase starts until the gate passes (exception: dev B may do Phase 0/infra tasks in parallel).

Suggested split: **Dev A = backend/voice/agents**, **Dev B = frontend/3D/infra**. Both review each other's PRs.

## Phase 0 — Foundations (Week 1–2, Dec 2026)
- Repo scaffold: `client/`, `server/`, `infrastructure/`, `docs/`, root `AGENTS.md`.
- Server: uv project, FastAPI app factory, `shared/` kernel, empty modules with all 5 layers, import-linter contracts passing, ruff/ty/pytest wired.
- Client: Next.js + TS strict, Biome, Tailwind + shadcn/ui, dependency-cruiser, Kubb config, Zustand stores skeleton, Supabase auth (login/logout).
- Supabase dev project; Alembic baseline migration (extensions, schemas, RLS lockdown, `profiles`, `interview_sessions`, `transcript_segments`).
- Docker Compose local stack (server, piston, coturn).
- CI: server-ci, client-ci, security.
- **Avatar day-1 check:** export one Avaturn avatar, confirm skeleton + blendshapes, record morph names.
- **Gate 0:** CI green on an end-to-end "hello" (authenticated `GET /me` from the client via Kubb hook).

## Phase 1 — Voice loop (Months 1–2, Dec 2026 – Jan 2027)
- Pipecat pipeline with SmallWebRTC transport + signaling endpoint; client voice provider + mic check.
- Deepgram Flux STT: all four turn events handled; thresholds configurable.
- Cartesia TTS with 3 cloned voices (only Tech used in this phase).
- InterruptArbiter (barge-in), SpeculativeTurnProcessor (single path), TurnLatencyObserver.
- `InterviewState` in-memory + Postgres checkpoint write-behind; SessionRegistry with capacity limit.
- Rule-based router + phase machine (single agent, DSA phase).
- Basic React UI: connect, captions, end session. **No 3D.**
- coturn with ephemeral credentials; test on campus Wi-Fi.
- Infra: Terragrunt modules for network, compute, ecr, secrets, oidc, cloudflare; deploy-server and deploy-client workflows.
- **Region benchmark:** ap-south-1 vs us-east-1 → ADR.
- **Gate 1:** Single Technical Agent, 5-minute verbal DSA interview, barge-in works, **P50 < 800 ms** benchmarked and documented, deployed to prod.

## Phase 2 — Boardroom & multi-agent panel (Months 3–4, Feb – Mar 2027)
- Three Avaturn avatars optimised; Mixamo pose clips retargeted; `scene/` boardroom (table, seats, camera rig, lighting, name plates).
- Pose transitions from `agent.state`; amplitude lip-sync with `MOUTH_SCALE`; blinking/look-at.
- All three speaking agents: personas, prompt builder, agent switcher (prompt + voice per turn), handoff tags.
- Full router priority list; Stress Tester rules + interrupt path; silence nudges.
- Silent Evaluator `turn_scorer` (PydanticAI) + `metrics.update` → Live Metrics sidebar.
- Thought events for route/interrupt decisions.
- Persona drift + stress tone evals.
- **Gate 2:** Full Panel mode (without coding) with 3D boardroom, Stress Tester interrupt demonstrated, agents distinct (persona eval passing). Demo-ready.

## Phase 3 — Ground truth & India Moat (Months 5–6, Apr – May 2027)
- Piston in compose with pinned languages; problem seed format + loader + reference-solution CI check.
- Monaco panel, run/submit, `code.result`, LLM injection, scaling profile.
- pgvector corpus: curated bootstrap set (target ≥ 300 questions across ≥ 8 companies), ingestion CLI, retrieval at phase boundaries.
- Company profiles (TCS, Infosys, Wipro/Cognizant, Amazon India, Google, Nvidia first), Company Mode, Branch Mode (CS/ECE/Mech), Focus, Blitz.
- Resume upload + parser + personalisation.
- Consent flow, PII scrubber, session-derived ingestion; contributions + quality gate + gift codes; admin review page.
- Start student outreach for sessions (Month 5).
- **Gate 3:** Amazon India Company Mode fully working with RAG-grounded questions and code execution; code follow-up grounding eval ≥ 90 %.

## Phase 4 — Ghost Mode, X-Ray & polish (Months 7–8, Jun – Jul 2027)
- Report generation: deterministic metrics (confidence from word timings, filler, pace), narrative, radar vs. baseline, Moment of Loss.
- X-Ray page; Ghost Mode timeline with thought bubbles and filters.
- Share links; session history; onboarding polish; mode selector.
- Latency regression suite; nightly latency run.
- Lip-sync user study (25 ratings).
- OSS cleanup: README, architecture diagram, one-command local boot (`docker compose up` + `pnpm dev`), sample corpus, demo video.
- Stretch: viseme lip-sync; Ghost Mode mini 3D replay; WebXR entry (`scene/xr/`).
- **Gate 4 (final):** Full demo — Panel Mode + coding + Ghost Mode + X-Ray; OSS repo published; success metrics table filled in with measured values.

## Ongoing
- Weekly: cost check (OpenAI/Deepgram/Cartesia/AWS), DB size check.
- Each phase: update docs + DECISIONS.md.
- Session corpus target: ≥ 500 consented sessions by end of Month 8 (needs ~60/month from Month 3 — plan cohort testing with 10–20 students per batch).
