# Instructions for AI coding agents working in this repository.

1. Read `docs/README.md` first, then `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/TECH_STACK.md`, `docs/REPO_STRUCTURE.md` and `docs/CODING_STANDARDS.md` before writing code.
2. Read the doc for the module you are changing (e.g. `docs/VOICE_PIPELINE.md`, `docs/AI_AGENTS.md`, `docs/DATABASE.md`).
3. Hard rules (see CODING_STANDARDS.md §1): library-first, strict module boundaries, pure domain layer, nothing blocking on the audio path, no secrets, no hardcoded model names, never edit generated code, docs updated in the same PR.
4. Before finishing a task, run:
   - `cd server && uv run ruff format && uv run ruff check --fix && uv run ty check && uv run lint-imports && uv run pytest -m "not evals and not latency"`
   - `cd client && pnpm biome check --write && pnpm tsc --noEmit && pnpm depcruise src && pnpm test`
5. If a third-party API differs from the docs, follow the real API and update the doc.
6. Never weaken CI checks, boundary contracts or security rules to make a task pass.
7. Always commit after major changes
8. Always promote Test Driven Development and Sub Agent driven development

