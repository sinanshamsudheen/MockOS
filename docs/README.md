# MockOS Documentation

MockOS is a multi-agent AI interview panel: a 3D virtual boardroom where three AI interviewers (Technical Lead, HR Manager, Stress Tester) interview a candidate by voice in real time, while a Silent Evaluator scores in the background.

This folder is the **source of truth** for humans and coding agents. If code and docs disagree, either fix the code or update the doc in the same PR — never leave them out of sync.

## Reading order (coding agents: read 1–5 before writing any code)


| #   | File                                                                                                                                                                        | What it answers                                                                     |
| --- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| 1   | [PRD.md](PRD.md)                                                                                                                                                            | What we are building and why. Features, modes, success metrics, non-goals.          |
| 2   | [ARCHITECTURE.md](ARCHITECTURE.md)                                                                                                                                          | How the system fits together. Runtime model, data flows, failure handling.          |
| 3   | [TECH\_STACK.md](TECH_STACK.md)                                                                                                                                             | Every library/service we use, why, and what we rejected.                            |
| 4   | [REPO\_STRUCTURE.md](REPO_STRUCTURE.md)                                                                                                                                     | Folder layout, the strict modular-monolith layer rules, import contracts.           |
| 5   | [CODING\_STANDARDS.md](CODING_STANDARDS.md)                                                                                                                                 | Conventions, tooling, and hard rules for anyone (or any agent) writing code.        |
| 6   | [VOICE\_PIPELINE.md](VOICE_PIPELINE.md)                                                                                                                                     | Pipecat pipeline, Deepgram Flux turn-taking, speculation, barge-in, latency budget. |
| 7   | [AI\_AGENTS.md](AI_AGENTS.md)                                                                                                                                               | Interviewer personas, routing rules, prompts, Silent Evaluator schemas, evals.      |
| 8   | [DATABASE.md](DATABASE.md)                                                                                                                                                  | Postgres (Supabase) schema, migrations, pgvector, retention.                        |
| 9   | [API.md](API.md)                                                                                                                                                            | REST endpoints and realtime (RTVI) message contracts.                               |
| 10  | [FRONTEND.md](FRONTEND.md)                                                                                                                                                  | Next.js app, 3D boardroom, avatars, state, generated API client, VR readiness.      |
| 11  | [CODE\_EXECUTION.md](CODE_EXECUTION.md)                                                                                                                                     | Piston sandbox, problem format, hidden tests, result injection.                     |
| 12  | [RAG.md](RAG.md)                                                                                                                                                            | Question corpus, ingestion, embeddings, retrieval.                                  |
| 13  | [SECURITY.md](SECURITY.md)                                                                                                                                                  | Auth, secrets, sandboxing, prompt injection, privacy/consent.                       |
| 14  | [INFRASTRUCTURE.md](INFRASTRUCTURE.md)                                                                                                                                      | Terragrunt/OpenTofu IaC, AWS, Cloudflare, CI/CD, secrets.                           |
| 15  | [TESTING.md](TESTING.md)                                                                                                                                                    | Test strategy, latency benchmarks, persona evals.                                   |
| 16  | [ROADMAP.md](ROADMAP.md)                                                                                                                                                    | 8-month phased plan with hard gates.                                                |
| 17  | [DECISIONS.md](DECISIONS.md)                                                                                                                                                | Architecture Decision Records (why things are the way they are).                    |
| 10b | [DESIGN.md](http://DESIGN.md)                                                                                                                                               | Visual design system (Linear-based, with MockOS overrides): colors, type, spacing, components. |                                                                                 |


## Project facts at a glance

- **Team:** 2 developers. **Duration:** 8 months (Dec 2026 → Jul 2027). Final-year project.
- **Scale target:** 1–2 concurrent interview sessions on a single backend instance.
- **Frontend:** Next.js + TypeScript on Cloudflare Workers (`client/`).
- **Backend:** Python, FastAPI, Pydantic, Pipecat, PydanticAI on one AWS EC2 instance (`server/`).
- **Data:** Supabase Postgres (+ pgvector) and Supabase Auth.
- **Voice:** Deepgram Flux (STT) → OpenAI (LLM) → Cartesia (TTS), over Pipecat SmallWebRTC + coturn.
- **IaC:** Terragrunt + OpenTofu (`infrastructure/`). **CI/CD:** GitHub Actions. **Secrets:** AWS Secrets Manager.

## Conventions used in these docs

- **MUST / MUST NOT / SHOULD / MAY** follow RFC 2119 meaning.
- `⚠ VERIFY` marks a detail that depends on a third-party API that may have changed. Check current docs before implementing.
- Library versions are intentionally not pinned here; `uv.lock` and `pnpm-lock.yaml` are the source of truth.