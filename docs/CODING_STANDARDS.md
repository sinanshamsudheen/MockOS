# Coding Standards

These rules apply to humans and coding agents equally. When in doubt, the stricter rule wins.

## 1. Hard rules (CI-enforced or review-blocking)

1. **Library first.** Before writing a generic utility, check [TECH_STACK.md](TECH_STACK.md). Do not hand-write: API clients (Kubb), retry loops (tenacity / PydanticAI retries), config parsing (pydantic-settings), JWT parsing (PyJWT), form validation (Zod + react-hook-form), state containers (Zustand).
2. **Module boundaries.** Cross-module imports only via `application/public.py` (backend) or `features/<x>/index.ts` (frontend). See [REPO_STRUCTURE.md](REPO_STRUCTURE.md).
3. **Domain purity.** `domain/` has no framework or I/O imports.
4. **No blocking on the audio path.** Inside Pipecat processors and the router: no DB awaits, no non-streaming HTTP calls. Use `shared.tasks.fire_and_forget()`.
5. **No secrets in code, images, logs, or client bundles.** Only `NEXT_PUBLIC_*` values that are genuinely public (Supabase URL, anon/publishable key, API base URL) may reach the browser.
6. **No hardcoded model names, voice IDs or thresholds.** Everything tunable is in `Settings` or persona config.
7. **Generated code is never edited** (`client/src/gen/**`, Alembic autogenerate output is reviewed but owned by us).
8. **Every new endpoint** has: a Pydantic request/response schema, auth dependency (unless explicitly public), an integration test, and appears correctly in OpenAPI (so Kubb regenerates).
9. **Every schema change** goes through an Alembic migration. Never modify the database by hand in prod.
10. **Docs in the same PR.** If behavior described in `docs/` changes, update the doc.

## 2. Python

- Formatting/lint: `uv run ruff format` and `uv run ruff check --fix`. Ruff rule sets: `E,F,I,UP,B,SIM,ASYNC,S,RUF,PT,N,TID`. `TID252` bans relative imports beyond the current package.
- Types: `uv run ty check`. All public functions fully typed. No `Any` in domain or application layers.
- Async everywhere for I/O. Never call sync network/DB libraries from async code. CPU-bound work → `asyncio.to_thread`.
- Pydantic models: `model_config = ConfigDict(frozen=True)` for value objects and DTOs; mutable only for `InterviewState`.
- IDs: `UUID` (uuid7 preferred for time ordering, via `uuid_utils` or Python 3.14 stdlib if available).
- Time: session-relative milliseconds (`int`) for anything on the transcript timeline; timezone-aware UTC `datetime` for wall-clock.
- Errors: raise typed domain/application errors (`SessionNotFound`, `CapacityFull`); map to HTTP in `shared/errors.py` handlers. Never return error dicts manually.
- Logging: Logfire / structured logging with `session_id` bound. Never log transcript text, resume content, or tokens at INFO+.
- Fire-and-forget tasks MUST go through `shared.tasks` so exceptions are logged and tasks are tracked/cancelled on shutdown.
- Dependency injection: constructor injection of ports; FastAPI `Depends` only in `api/` to fetch services from the container built in `bootstrap.py`.

### Naming
- Modules/files: `snake_case`. Classes: `PascalCase`. Ports: `XxxRepository`, `XxxProvider` (Protocols). Implementations: `SqlXxxRepository`, `CartesiaTtsProvider`.
- Use-case functions/classes named by intent: `start_session`, `submit_code`, `generate_report`.

## 3. TypeScript

- `strict: true`, `noUncheckedIndexedAccess: true`.
- Biome for lint + format (`pnpm biome check --write`). No ESLint/Prettier.
- Server components by default; `"use client"` only where needed. The boardroom route is client-only and loaded with `next/dynamic({ ssr: false })`.
- Data fetching only through Kubb-generated TanStack Query hooks. Never `fetch` the backend directly in components.
- Zustand: one store per concern; selectors always (`useRoomStore(s => s.activeAgent)`). Per-frame values (mouth amplitude) are read via `useRoomStore.getState()` / `subscribe` inside `useFrame`, never via React state.
- No `any`. Use generated types/Zod schemas.
- Components: function components, named exports, colocated tests `*.test.tsx`.

## 4. Git & PRs

- Trunk-based: short-lived branches off `main`, squash merge.
- Branch names: `feat/<scope>-<short>`, `fix/...`, `chore/...`, `docs/...`.
- Conventional Commits: `feat(interview): add stress interrupt rule`. Scope = module name or `client`, `infra`, `docs`.
- PR checklist (template in `.github/pull_request_template.md`):
  - [ ] Linked FR/NFR IDs from PRD
  - [ ] Tests added/updated
  - [ ] Boundaries respected (import-linter / dependency-cruiser pass)
  - [ ] OpenAPI changes regenerate Kubb client
  - [ ] Docs updated
  - [ ] No secrets / PII in logs
- `main` is protected: required checks = server-ci, client-ci (and infra plan when `infrastructure/**` changes).

## 5. Commands cheat sheet

```bash
# server
cd server
uv sync
uv run ruff format && uv run ruff check --fix
uv run ty check
uv run lint-imports
uv run pytest -m "not evals and not latency"
uv run alembic revision --autogenerate -m "msg" && uv run alembic upgrade head
uv run fastapi dev src/mockos/main.py

# client
cd client
pnpm install
pnpm biome check --write
pnpm depcruise src
pnpm kubb generate          # requires server running or openapi.json snapshot
pnpm test && pnpm build

# everything locally
docker compose up --build
```

## 6. Guidance for coding agents

- Start every task by reading `docs/README.md` and the docs for the module you touch.
- Prefer small, vertical slices that keep CI green.
- If a requirement is ambiguous, implement the simplest version consistent with the PRD and leave a `# TODO(decision): ...` plus a note in the PR — don't invent product behavior.
- If a third-party API differs from what a doc says (`⚠ VERIFY` items especially), follow the real API and update the doc in the same PR.
- Never weaken a CI check, boundary contract or security rule to make a task pass.
