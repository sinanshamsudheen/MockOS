# Architecture Decision Records

Format: short ADRs. Status: `Accepted`, `Superseded by ADR-x`, `Proposed`. Add new ADRs at the bottom; never delete old ones.

---

### ADR-001 — Modular monolith with a single backend instance
**Status:** Accepted (2026-12-03)
**Context:** 2 developers, 1–2 concurrent sessions, latency-sensitive in-process state.
**Decision:** One FastAPI process hosts API, signaling, all Pipecat pipelines and background tasks. Strict module boundaries (api / application / domain / persistence / providers) enforced by import-linter.
**Consequences:** Simple ops, fastest state access. Horizontal scaling would require session affinity and externalised state (revisit only if needed).

### ADR-002 — Cascaded STT → LLM → TTS instead of speech-to-speech
**Status:** Accepted
**Context:** S2S models (e.g. OpenAI Realtime) are simpler and natural-sounding but offer only preset voices, one persona per session, weaker word-level timestamps, less control over turn-taking, and higher per-minute cost.
**Decision:** Cascaded pipeline: Deepgram Flux → OpenAI (via Pipecat) → Cartesia.
**Consequences:** Three cloned voices, deterministic agent switching, precise transcripts for Ghost Mode/X-Ray, structured code-result injection. More components to tune for latency. An S2S comparison may be added as a research experiment in Focus mode only.

### ADR-003 — Pipecat as the voice framework
**Status:** Accepted
**Decision:** Pipecat (Python) pipeline per session.
**Consequences:** Native Flux, Cartesia, OpenAI services; interruption handling; RTVI client protocol; fits the Python backend.

### ADR-004 — No Redis; in-memory hot state + Postgres write-behind
**Status:** Accepted (supersedes PRD v5 Redis write-behind)
**Context:** All agents run as coroutines in one process; sharing data is a memory access. Redis would add a network round trip and a service.
**Decision:** `InterviewState` lives in memory; checkpoints and logs are written to Postgres via fire-and-forget tasks.
**Consequences:** Crash recovery from last per-turn checkpoint. Re-add Redis only with multiple backend instances.

### ADR-005 — PydanticAI for structured LLM work; no LangGraph
**Status:** Accepted
**Context:** Router is a small deterministic state machine. Structured outputs need validation and retries; personas need evals.
**Decision:** Router + phase machine in plain Python (`interview/domain`). PydanticAI for all structured calls; pydantic-evals for evals. Spoken turns use Pipecat's OpenAI LLM service.
**Consequences:** Less framework overhead on the hot path; two LLM call paths to maintain (documented in AI_AGENTS.md §1). `pydantic-graph` may be used to visualise the phase machine if useful.

### ADR-006 — SmallWebRTC + coturn instead of LiveKit
**Status:** Accepted
**Context:** 1:1 sessions; LiveKit adds a media-server hop and free-tier hard caps; self-hosting LiveKit adds ops.
**Decision:** Pipecat SmallWebRTCTransport (direct peer connection) with self-hosted coturn (ephemeral credentials) for NAT traversal.
**Consequences:** Lowest latency, zero extra cost. Pipecat transport is selected by config, so moving to Daily/LiveKit later is a config change. We own TURN reliability.

### ADR-007 — Avaturn avatars (ReadyPlayerMe shut down)
**Status:** Accepted
**Context:** ReadyPlayerMe was acquired by Netflix and shut down its public services on 31 Jan 2026.
**Decision:** Semi-realistic Avaturn GLB avatars + Mixamo animation clips, optimised with gltf-transform, committed as static assets.
**Consequences:** No runtime vendor dependency. Must verify blendshapes on day 1. Semi-realism tolerates amplitude lip-sync better than photoreal (uncanny valley).

### ADR-008 — pgvector on Supabase instead of Chroma
**Status:** Accepted
**Decision:** Embeddings in `corpus.questions.embedding` with HNSW index.
**Consequences:** One fewer service; transactional consistency with question metadata. Watch the 500 MB free-tier limit.

### ADR-009 — Single-path speculative pre-warm
**Status:** Accepted (supersedes PRD v5 dual-path)
**Context:** Dual-path doubled speculative token spend. The routing inputs (comfort history, phase, stress flags) are known from the previous completed turn at EagerEndOfTurn time.
**Decision:** Decide the route once at EagerEOT from previous-turn state; pre-warm only that path. Current-answer quality affects the next decision (one-turn lag).
**Consequences:** ~Half the speculative cost; simpler commit logic. Stress trigger may fire one turn later than a theoretical dual-path design — acceptable given the "≥ 2 consecutive turns" rule.

### ADR-010 — Hosting: Cloudflare Workers (frontend), AWS EC2 (backend), Supabase (data/auth)
**Status:** Accepted
**Decision:** Next.js via vinext on Workers; backend + Piston + coturn + Caddy via Docker Compose on one EC2 instance; Supabase free tier.
**Consequences:** Piston's privileged container requirement is satisfied; WebRTC UDP ports controllable. Region chosen by ADR-013 benchmark.

### ADR-011 — Infrastructure as code with Terragrunt + OpenTofu; CI/CD with GitHub Actions; secrets in AWS Secrets Manager
**Status:** Accepted
**Decision:** `/infrastructure` with Terragrunt live config and OpenTofu modules; S3 state with native locking; GitHub OIDC roles; one JSON secret per environment read by the instance role.
**Consequences:** Reproducible infra; no long-lived cloud keys in CI; secret values never in state.

### ADR-012 — Frontend tooling: Next.js, Biome, Kubb, Zustand, shadcn/ui
**Status:** Accepted
**Decision:** As listed in TECH_STACK.md. Astro rejected (content-site oriented; app is highly interactive). API client fully generated by Kubb.
**Consequences:** Boardroom route must be client-only; Kubb diff check in CI.

### ADR-013 — Backend region
**Status:** Proposed — decide at end of Phase 1
**Context:** Users in India; STT/LLM/TTS providers mostly US-hosted.
**Decision:** Benchmark end-to-end latency from India with EC2 in `ap-south-1` vs `us-east-1`; choose lower P50 with acceptable P95.
**Consequences:** Record numbers here.

### ADR-014 — Model names are configuration
**Status:** Accepted
**Decision:** `LLM_MODEL_SPOKEN`, `LLM_MODEL_FAST`, `LLM_MODEL_REPORT`, `EMBEDDING_MODEL`, `CARTESIA_MODEL`, `DEEPGRAM_FLUX_MODEL` in settings; chosen by TTFT benchmark and evals.

### ADR-015 — No offline demo mode
**Status:** Accepted (removes PRD v5 Whisper/Ollama/Kokoro fallback)
**Consequences:** Demos require internet; mitigate with a mobile hotspot backup and a recorded demo video.

### ADR-016 — Corpus bootstrap by manual curation, not scraping
**Status:** Accepted
**Context:** Bulk-scraping GFG/AmbitionBox likely violates their terms and undermines the "proprietary corpus" claim.
**Decision:** Team-curated, paraphrased questions informed by public experiences; Reddit only via official API; plus consented session data and contributions.
