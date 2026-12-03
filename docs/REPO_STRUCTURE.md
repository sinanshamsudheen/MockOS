# Repository Structure & Module Rules

MockOS is a **modular monolith**: one deployable backend, internally split into modules with strictly enforced boundaries. Modularity is **not optional** — CI fails on any boundary violation.

## 1. Top level

```
mockos/
├── client/                 # Next.js frontend
├── server/                 # FastAPI + Pipecat backend
├── infrastructure/         # Terragrunt + OpenTofu
├── docs/                   # You are here
├── .github/workflows/      # CI/CD
├── docker-compose.yml      # local + prod runtime (server, piston, coturn, caddy)
├── docker-compose.override.yml  # local-only overrides (hot reload, ports)
├── AGENTS.md               # short pointer for coding agents → docs/README.md
└── README.md
```

## 2. Backend layout

```
server/
├── pyproject.toml          # uv project; ruff, ty, pytest, import-linter config
├── uv.lock
├── Dockerfile
├── alembic.ini
├── migrations/             # Alembic env + versions
├── src/mockos/
│   ├── main.py             # FastAPI app factory; mounts module routers
│   ├── bootstrap.py        # Composition root: builds providers, repos, services; wires DI
│   ├── shared/             # Shared kernel (small, stable, no business logic)
│   │   ├── config.py       # pydantic-settings Settings
│   │   ├── db.py           # async engine, session factory, Base
│   │   ├── auth.py         # current_user FastAPI dependency (JWT via JWKS)
│   │   ├── errors.py       # base error types + FastAPI exception handlers
│   │   ├── events.py       # in-process event bus (typed, async)
│   │   ├── clock.py        # session-relative time helpers
│   │   ├── tasks.py        # fire_and_forget(), bounded background task group
│   │   └── types.py        # shared IDs (SessionId, UserId), enums used across modules
│   └── modules/
│       ├── identity/
│       ├── interview/
│       ├── voice/
│       ├── agents/
│       ├── evaluation/
│       ├── code_exec/
│       └── corpus/
└── tests/
    ├── unit/<module>/
    ├── integration/<module>/
    ├── evals/              # pydantic-evals suites
    └── latency/            # benchmark harness
```

### 2.1 Inside every module

```
modules/<name>/
├── __init__.py
├── api/                    # FastAPI routers, request/response schemas, dependencies
│   ├── router.py
│   └── schemas.py
├── application/            # Use cases / services, ports (Protocols), public facade
│   ├── public.py           # THE ONLY thing other modules may import
│   ├── ports.py            # Protocols for repositories & providers
│   └── services.py         # (or one file per use case)
├── domain/                 # Pure business logic: entities, value objects, rules, domain events
│   ├── models.py
│   ├── rules.py
│   └── events.py
├── persistence/            # SQLAlchemy ORM models + repository implementations of ports
│   ├── orm.py
│   └── repositories.py
└── providers/              # Adapters to external services implementing ports
    └── <service>.py        # e.g. cartesia.py, piston.py, openai_embeddings.py
```

A module MAY omit a layer it doesn't need (e.g. `agents` has no `persistence/`), but MUST NOT invent new top-level layers.

## 3. Layer rules

Dependency direction (→ = "may import"):

```
api ──────────► application ──────────► domain
                    ▲      ▲
persistence ────────┘      │      (persistence & providers implement
providers ─────────────────┘       ports defined in application)
persistence ──► domain
providers   ──► domain
```

| Layer | MAY import | MUST NOT import | Contains |
|---|---|---|---|
| `domain` | stdlib, `pydantic`, `mockos.shared.types` | FastAPI, SQLAlchemy, Pipecat, PydanticAI, httpx, any other layer | Entities, value objects, pure rules (router decision, comfort math, scoring formulas) |
| `application` | own `domain`, `shared`, **other modules' `application.public`** | own `api`/`persistence`/`providers`; other modules' internals | Use cases, ports (Protocols), orchestration, the public facade |
| `api` | own `application`, `shared` | own `domain` directly (map via schemas), `persistence`, `providers` | Routers, HTTP schemas, auth dependencies |
| `persistence` | own `domain`, own `application.ports`, `shared.db` | `api`, `providers`, other modules | ORM models, repositories |
| `providers` | own `domain`, own `application.ports`, `shared.config`, third-party SDKs | `api`, `persistence`, other modules | SDK/HTTP adapters, Pipecat services/processors (in `voice`) |

**Composition root:** only `bootstrap.py` and `main.py` may import concrete `persistence` and `providers` classes to wire them into `application` services. Everything else depends on ports.

### 3.1 Cross-module communication

1. **Synchronous:** call another module's `application/public.py` facade. Facades expose functions/classes that accept and return **Pydantic DTOs defined in `public.py`** (never ORM models, never another module's domain objects).
2. **Asynchronous:** publish a domain event on `shared.events` bus (e.g. `TurnCompleted`, `SessionEnded`, `CodeEvaluated`). Subscribers are registered in `bootstrap.py`.
3. **Database:** each module owns its tables. No cross-module joins in SQL. No foreign keys *into* another module's tables except to `auth.users` and `interview_sessions.id` (the shared aggregate root — see [DATABASE.md](DATABASE.md)).

### 3.1.1 Edges the graph does not allow: consumer-owned ports wired in `bootstrap.py`

When a module needs data or an action from a module it may **not** import, it declares a Protocol in its own `application/ports.py` and `bootstrap.py` adapts the other module's `public.py` to it (dependency inversion at the composition root). Current ports:

| Consumer port | Implemented in bootstrap over |
|---|---|
| `interview.application.ports.IceServerProvider` | `voice.public.VoiceFacade.mint_ice_servers` |
| `code_exec.application.ports.SessionGate` | `interview.public.InterviewFacade.get_session_access` |
| `evaluation.application.ports.SessionDirectory` / `CandidateNames` / `CompanyBaselines` | `interview.public` / `identity.public` / `corpus.public` |
| `corpus.application.ports.GiftCodeIssuer` | `identity.public.IdentityFacade.issue_gift_code` |
| `identity.application.ports.ResumeParser` | `agents.public.AgentsFacade.parse_resume` |
| `shared.auth.AdminChecker` | `identity.public.IdentityFacade.is_admin` |

Push-style flows use `shared.events` (events are defined in the shared kernel): `CodeEvaluated` (code_exec → interview + voice `code.result`), `CodeProblemOpened` (→ voice `code.open`), `TurnScored` (evaluation → interview + voice `metrics.update`), `PhaseChanged`, `NoticeRaised`, `SessionEnding`, `SessionEnded`, `ReportReady` (→ interview triggers corpus session ingestion), `SessionInterrupted` (→ voice drops the pipeline so a resumed session can attach), `AccountDeleted` (→ interview ends the user's live session and drops its queued writes).

### 3.2 Allowed module dependency graph

```
voice      → interview, agents
interview  → agents, code_exec, corpus, evaluation, identity   (ARCHITECTURE.md §3 diagram omits identity; this list wins)
evaluation → agents
corpus     → agents
code_exec  → (none)
agents     → (none)
identity   → (none)
```
Anything else is a violation. Cycles are forbidden. If you need a new edge, add an ADR to [DECISIONS.md](DECISIONS.md) and update the import-linter config.

### 3.3 import-linter contracts (in `server/pyproject.toml`)

```toml
[tool.importlinter]
root_package = "mockos"

# 1. Layers inside every module
[[tool.importlinter.contracts]]
name = "Module layers"
type = "layers"
containers = [
  "mockos.modules.identity", "mockos.modules.interview", "mockos.modules.voice",
  "mockos.modules.agents", "mockos.modules.evaluation", "mockos.modules.code_exec",
  "mockos.modules.corpus",
]
layers = [
  "api",
  "persistence | providers",
  "application",
  "domain",
]

# 1b. Layers contracts allow higher → lower imports, so explicitly forbid api → persistence/providers
[[tool.importlinter.contracts]]
name = "API layer only talks to application"
type = "forbidden"
source_modules = ["mockos.modules.*.api"]
forbidden_modules = ["mockos.modules.*.persistence", "mockos.modules.*.providers"]

# 2. Domain purity
[[tool.importlinter.contracts]]
name = "Domain is framework-free"
type = "forbidden"
source_modules = ["mockos.modules.*.domain"]
forbidden_modules = ["fastapi", "sqlalchemy", "pipecat", "pydantic_ai", "httpx", "openai"]

# 3. Only public facades cross module lines
[[tool.importlinter.contracts]]
name = "Cross-module access only via application.public"
type = "forbidden"
source_modules = ["mockos.modules.voice"]
forbidden_modules = [
  "mockos.modules.interview.domain", "mockos.modules.interview.persistence",
  "mockos.modules.interview.providers", "mockos.modules.interview.api",
  "mockos.modules.agents.domain", "mockos.modules.agents.providers",
]
# ...one such contract per module edge (generate the full list; keep it exhaustive)

# 4. No cycles / disallowed edges
[[tool.importlinter.contracts]]
name = "Leaf modules"
type = "forbidden"
source_modules = ["mockos.modules.agents", "mockos.modules.code_exec", "mockos.modules.identity"]
forbidden_modules = [
  "mockos.modules.interview", "mockos.modules.voice", "mockos.modules.evaluation",
  "mockos.modules.corpus",
]
```
**Verified against import-linter 2.17** (the real contracts are in `server/pyproject.toml`, 26 of them):
- `forbidden` contracts forbid **indirect** imports by default, so the "only via `application.public`" contracts forbid the whole target module with `allow_indirect_imports = true` and `ignore_imports = ["mockos.modules.<src>.** -> mockos.modules.<dst>.application.public"]` (otherwise `voice → interview.application.public → interview.domain` would be flagged). The disallowed-edge ("only allowed module edges") contracts stay strict.
- External packages in `forbidden_modules` need `include_external_packages = true` at the root.
- Wildcards (`mockos.modules.*.api`) and `"persistence | providers"` (independent siblings) work as written.
- Extra contracts: the shared kernel never imports modules; modules never import `bootstrap`/`main`; each module's `persistence`/`providers` never import other modules.

## 4. Where specific things live

| Thing | Location |
|---|---|
| `InterviewState`, phase machine, router decision function | `interview/domain/` |
| SessionRegistry (active sessions, capacity) | `interview/application/` |
| Interrupt rules (pure) | `interview/domain/rules.py` |
| InterruptArbiter, SpeculativeTurnProcessor (Pipecat `FrameProcessor`s) | `voice/providers/pipecat/processors/` |
| Pipeline assembly | `voice/application/pipeline_factory.py` (depends on ports) + `voice/providers/pipecat/` (concrete) |
| SmallWebRTC signaling endpoint | `voice/api/router.py` |
| TURN credential minting | `voice/application/turn.py` |
| Persona definitions & prompt builders | `agents/domain/personas.py`, `agents/application/prompts.py` |
| PydanticAI agent instances | `agents/providers/pydantic_ai_agents.py` |
| Evaluator scoring use case | `evaluation/application/` (calls `agents.public`) |
| Confidence/filler/pace math | `evaluation/domain/metrics.py` (pure, heavily unit-tested) |
| Piston client | `code_exec/providers/piston.py` |
| Embeddings client | `corpus/providers/openai_embeddings.py` |
| Supabase Storage client | `identity/providers/supabase_storage.py` |

## 5. Frontend layout

```
client/
├── package.json  pnpm-lock.yaml  biome.json  .dependency-cruiser.cjs
├── kubb.config.ts           # input: ../server/openapi.json; output: src/gen/api (realtime: src/gen/realtime.ts)
├── next.config.ts  wrangler.jsonc
├── public/avatars/          # optimized GLBs + animation clips
└── src/
    ├── app/                 # Next.js routes ONLY (thin: compose features)
    │   ├── (marketing)/page.tsx
    │   ├── (auth)/login/  auth/callback/
    │   ├── (app)/dashboard/  onboarding/  interview/new/
    │   ├── (app)/interview/[sessionId]/   # boardroom (client-only)
    │   ├── (app)/reports/[sessionId]/  reports/[sessionId]/ghost/
    │   ├── (app)/contribute/  admin/
    │   └── share/[token]/
    ├── features/            # mirrors backend modules
    │   ├── identity/        # onboarding forms, consent, resume upload
    │   ├── interview/       # session setup, room shell, captions, controls
    │   ├── voice/           # Pipecat client provider, RTVI handlers, mic check
    │   ├── evaluation/      # X-Ray report, Ghost Mode, metrics sidebar
    │   ├── code_exec/       # Monaco panel, run/submit
    │   └── corpus/          # contribution flow, admin review
    ├── scene/               # R3F boardroom: Room, Avatar, CameraRig, Lighting, xr/ (later)
    ├── stores/              # Zustand stores (roomStore, transcriptStore, metricsStore)
    ├── components/ui/       # shadcn/ui generated components
    ├── lib/                 # supabase client, kubb fetch client config, utils
    └── gen/                 # Kubb output — DO NOT EDIT
```

### 5.1 Frontend boundary rules (dependency-cruiser)
- `app/**` may import from `features/**`, `components/**`, `lib/**`, `stores/**`, `scene/**`.
- `features/X/**` MUST NOT import `features/Y/**` internals; only `features/Y/index.ts` (public barrel).
- `scene/**` MUST NOT import `features/**` or `gen/**`; it reads from `stores/**` only. (Keeps the 3D scene reusable in XR.)
- Nothing imports from `app/**`.
- `gen/**` is imported only through `lib/api.ts` re-exports or feature hooks — never edited.

## 6. Infrastructure layout
See [INFRASTRUCTURE.md](INFRASTRUCTURE.md#2-repository-layout).
