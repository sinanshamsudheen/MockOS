# Tech Stack

Guiding principle: **use a maintained library before writing boilerplate.** Hand-written code is reserved for MockOS-specific logic (routing, personas, scoring, arbitration). If you are about to write a generic utility (HTTP client, retry loop, config loader, API client, form validation, date handling), stop and find the library listed here or propose one in a PR.

## Backend (`server/`)

| Concern | Choice | Notes |
|---|---|---|
| Language | Python 3.12+ | 3.13 if all deps support it |
| Package / env manager | **uv** (Astral) | `uv sync`, `uv run`, `uv.lock` committed |
| Lint + format | **ruff** (Astral) | Replaces black, isort, flake8, pyupgrade |
| Type checker | **ty** (Astral, beta) | Accepted beta risk. If a blocker appears, fall back to pyright temporarily and record in DECISIONS.md |
| Web framework | **FastAPI** | One uvicorn worker (sessions live in-process) |
| Validation / models | **Pydantic v2** | Domain models, API schemas, LLM output schemas |
| Settings | **pydantic-settings** | Env vars + AWS Secrets Manager JSON loaded at startup |
| DB access | **SQLAlchemy 2.0 (async)** + **asyncpg** | Repositories only in `persistence/` layers |
| Migrations | **Alembic** | Alembic owns the schema, not Supabase migrations |
| Vector search | **pgvector** (`pgvector` Python package) | HNSW index, cosine distance |
| Voice framework | **Pipecat** (`pipecat-ai[deepgram,cartesia,openai,webrtc]`) | Frame-based pipeline; one pipeline per session |
| Transport | **Pipecat SmallWebRTCTransport** | Direct peer connection browser ↔ server; RTVI over data channel |
| TURN | **coturn** (Docker) | `use-auth-secret`; backend mints short-lived credentials |
| STT | **Deepgram Flux** via `DeepgramFluxSTTService` | Native turn detection (StartOfTurn / EagerEndOfTurn / TurnResumed / EndOfTurn) — no VAD/turn analyzer needed |
| TTS | **Cartesia** via `CartesiaTTSService` | Per-agent cloned voices; model name in config |
| Spoken LLM | **OpenAI** via Pipecat's OpenAI LLM service | Streams tokens straight into TTS; handles interruptions |
| Structured LLM | **PydanticAI** | Evaluator scoring, thought events, report sections, resume parsing, contribution quality gate, PII scrubbing |
| LLM evals | **pydantic-evals** | Persona drift, evaluator calibration |
| Embeddings | OpenAI embeddings (`text-embedding-3-small`, 1536 dims) via OpenAI SDK | Model in config |
| HTTP client | **httpx** (async) | Piston, any REST provider |
| Retries | PydanticAI built-in retries for LLM output; **tenacity** for provider HTTP calls | Never hand-roll retry loops |
| Auth verification | **PyJWT** with `PyJWKClient` | Verifies Supabase JWTs via JWKS (asymmetric keys) |
| Supabase Storage | **supabase-py** (storage only) | Resume upload/download with service key |
| PDF text extraction | **pymupdf** | Then PydanticAI → structured resume |
| Observability | **Logfire** | Instruments FastAPI, PydanticAI, httpx, SQLAlchemy |
| Module boundaries | **import-linter** | Layer + independence contracts, CI-enforced |
| Testing | **pytest**, **pytest-asyncio**, **respx** (httpx mocking), **polyfactory** (model factories), **testcontainers** (Postgres+pgvector) | |
| Code sandbox | **Piston** (self-hosted Docker, privileged) | Internal network only |

## Frontend (`client/`)

| Concern | Choice | Notes |
|---|---|---|
| Framework | **Next.js** (App Router) + **TypeScript** (strict) | |
| Hosting adapter | **vinext** on Cloudflare Workers | Cloudflare's recommended path. Verified on setup (vinext 1.4 builds the App Router app incl. `proxy.ts`, see FRONTEND.md §1). Fallback: `@opennextjs/cloudflare` if a needed feature breaks |
| Package manager | **pnpm** | |
| Lint + format | **Biome** | Single tool; replaces ESLint + Prettier |
| Boundary checks | **dependency-cruiser** | Enforces feature isolation (see REPO_STRUCTURE.md) |
| Styling | **Tailwind CSS** | |
| Components | **shadcn/ui** (Radix primitives) | Charts via shadcn charts (Recharts) for radar/gauges |
| API client | **Kubb** (v5) generating from the committed `server/openapi.json` | Adapter `@kubb/adapter-oas`; plugins: TS types, Zod schemas, client, TanStack Query hooks, faker + MSW mocks. Output in `src/gen/api/` (never hand-edited) |
| Server state | **TanStack Query** | Via Kubb hooks |
| Client state | **Zustand** | Room/avatar/transcript/metrics stores; transient subscriptions for per-frame data |
| Forms | **react-hook-form** + **Zod** (Kubb-generated schemas) | |
| Auth | **@supabase/ssr** + **@supabase/supabase-js** | Auth only — no table queries from the browser |
| Voice client | **@pipecat-ai/client-js**, **@pipecat-ai/client-react**, **@pipecat-ai/small-webrtc-transport** | RTVI events, audio tracks |
| 3D | **three**, **@react-three/fiber**, **@react-three/drei** | `useGLTF`, `useAnimations`, `CameraControls` / lerped camera |
| VR (later) | **@react-three/xr** | Not in Phase 1–3; architecture keeps it a drop-in |
| Avatars | **Avaturn** GLB exports, animations from **Mixamo** | Optimised with **@gltf-transform/cli** (meshopt + texture resize) |
| Code editor | **@monaco-editor/react** | |
| Toasts / banners | **sonner** (shadcn) | |
| Testing | **Vitest** + **@testing-library/react**, **Playwright** (e2e smoke) | |

## Data & platform

| Concern | Choice |
|---|---|
| Database | **Supabase Postgres** (free tier) with `vector` extension |
| Auth | **Supabase Auth** — Google OAuth + email magic link |
| File storage | **Supabase Storage** (private `resumes` bucket) |
| Backend host | **AWS EC2** (single instance, Docker Compose) |
| Reverse proxy / TLS | **Caddy** (automatic HTTPS) |
| Container registry | **AWS ECR** |
| Secrets | **AWS Secrets Manager** — one JSON secret per environment |
| IaC | **Terragrunt** + **OpenTofu** in `/infrastructure` |
| State backend | S3 with native lockfile (no DynamoDB) |
| CI/CD | **GitHub Actions** with AWS OIDC (no long-lived AWS keys) |
| Frontend deploy | `wrangler deploy` to **Cloudflare Workers** |
| DNS | **Cloudflare** (managed by OpenTofu) |
| Dependency updates | **Renovate** or Dependabot (pick one; Renovate preferred for uv + pnpm grouping) |

## Third-party AI services

| Service | Used for | Config keys |
|---|---|---|
| Deepgram | Flux STT | `DEEPGRAM_API_KEY`, `DEEPGRAM_FLUX_MODEL`, `FLUX_EAGER_EOT_THRESHOLD`, `FLUX_EOT_THRESHOLD` |
| Cartesia | TTS, voice clones | `CARTESIA_API_KEY`, `CARTESIA_MODEL`, `VOICE_ID_TECH`, `VOICE_ID_HR`, `VOICE_ID_STRESS` |
| OpenAI | Spoken turns, structured tasks, embeddings | `OPENAI_API_KEY`, `LLM_MODEL_SPOKEN`, `LLM_MODEL_FAST`, `LLM_MODEL_REPORT`, `EMBEDDING_MODEL` |

**Model selection rule:** for `LLM_MODEL_SPOKEN` pick the lowest time-to-first-token **non-reasoning** (or minimal-reasoning) model that passes persona evals. Benchmark TTFT from the production region before choosing. `LLM_MODEL_FAST` is the cheapest model that passes evaluator calibration evals. Never hardcode model names in code.

## Rejected / removed (do not reintroduce without an ADR)

| Rejected | Reason |
|---|---|
| ReadyPlayerMe | Service shut down 31 Jan 2026 |
| LangGraph | Overhead for a small deterministic router; PydanticAI covers structured work |
| Redis | Single process; in-memory state is faster; Postgres covers persistence |
| LiveKit (Cloud or self-hosted) | Extra media hop and quota caps; unnecessary for 1:1 sessions |
| Chroma | pgvector removes a service |
| OpenAI Realtime / speech-to-speech | No voice cloning, weak multi-persona control, weak word timestamps, higher cost. See ADR-002 |
| Celery / RQ / any worker queue | asyncio tasks suffice at this scale |
| ESLint + Prettier | Biome |
| Hand-written API client (fetch wrappers) | Kubb generates it |
| Redux / Context-for-everything | Zustand |
