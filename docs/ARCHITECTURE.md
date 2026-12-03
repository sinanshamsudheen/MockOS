# Architecture

## 1. System overview

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js app<br/>React + R3F boardroom]
    PC[Pipecat client-js<br/>SmallWebRTC transport]
  end

  subgraph Cloudflare
    W[Workers: Next.js<br/>(vinext)]
    DNS[DNS]
  end

  subgraph AWS_EC2[AWS EC2 — Docker Compose]
    CADDY[Caddy<br/>TLS reverse proxy]
    API[mockos-server<br/>FastAPI + Pipecat + PydanticAI]
    PISTON[Piston<br/>code sandbox]
    TURN[coturn<br/>TURN relay]
  end

  subgraph Supabase
    AUTH[Supabase Auth]
    PG[(Postgres + pgvector)]
    STORE[Storage<br/>resumes]
  end

  subgraph External_APIs
    DG[Deepgram Flux STT]
    OAI[OpenAI LLM + embeddings]
    CA[Cartesia TTS]
  end

  UI -- HTTPS REST (Kubb client) --> CADDY --> API
  PC -- WebRTC audio + data channel --> API
  PC -. relay when needed .-> TURN -.-> API
  UI -- auth --> AUTH
  W --> UI
  API --> PG
  API --> STORE
  API -- verify JWT via JWKS --> AUTH
  API --> DG
  API --> OAI
  API --> CA
  API -- internal docker network --> PISTON
```

**One backend process** (`mockos-server`) hosts the REST API, the WebRTC signaling endpoint, every live Pipecat pipeline (one asyncio task per interview session), and all background evaluation work. There is no message broker, no Redis and no worker fleet. This is deliberate: at 1–2 concurrent sessions, in-process asyncio is the fastest and simplest option. See [DECISIONS.md](DECISIONS.md) ADR-004.

## 2. Runtime model

| Concern | Where it lives |
|---|---|
| HTTP API | FastAPI app, uvicorn, 1 worker process |
| Live interview | `asyncio.Task` per session running a Pipecat `PipelineTask` |
| Hot interview state | `InterviewState` object in process memory, owned by the session's task |
| Persistent state | Postgres; written behind via `asyncio.create_task` at turn boundaries |
| Background work (evaluator scoring, report generation, resume parsing, corpus ingestion) | `asyncio.create_task` on the same event loop, bounded by a semaphore. CPU-heavy work (PDF parsing) via `asyncio.to_thread` |
| Code execution | HTTP call to Piston container on the internal Docker network |

**Rule:** nothing on the critical audio path may `await` network I/O except the STT/LLM/TTS streams themselves. Database writes, evaluator calls and event logging are always fire-and-forget tasks with error logging.

### 2.1 Session lifecycle

```mermaid
sequenceDiagram
  participant C as Client
  participant API as FastAPI
  participant S as SessionRegistry
  participant P as Pipecat pipeline
  participant DB as Postgres

  C->>API: POST /api/v1/sessions {mode, company, branch}
  API->>API: check auth, check capacity (MAX_CONCURRENT_SESSIONS)
  API->>DB: insert interview_sessions (status=created)
  API-->>C: {session_id, ice_servers (ephemeral TURN creds)}
  C->>API: POST /api/v1/sessions/{id}/webrtc/offer (SDP)
  API->>S: create InterviewState, start pipeline task
  S->>P: run(pipeline)
  API-->>C: SDP answer
  Note over C,P: Audio both ways + RTVI data-channel messages
  P->>DB: write-behind: transcript segments, checkpoints, evaluator events
  C->>API: POST /api/v1/sessions/{id}/end (or time limit)
  P->>S: stop, final checkpoint
  S->>API: spawn report generation task
  C->>API: GET /api/v1/reports/{id} (poll until status=ready)
```

### 2.2 Capacity control
- `SessionRegistry` holds active sessions; `POST /sessions` returns `503 capacity_full` with `Retry-After` when `len(active) >= MAX_CONCURRENT_SESSIONS` (default 2).
- One active session per user at a time (`409 session_already_active`).
- Hard session time limit per mode (+5 min grace) enforced by the session task.

### 2.3 Crash/restart behavior
- On process restart, sessions with `status=active` are marked `interrupted`.
- The client offers "resume from last checkpoint" (≤ 30 s since last checkpoint) or "end and generate report". Resume rebuilds `InterviewState` from `session_state_checkpoints` and transcript history.

## 3. Module map (backend)

Strict modular monolith. Full rules in [REPO_STRUCTURE.md](REPO_STRUCTURE.md).

```mermaid
flowchart TB
  identity
  interview
  voice
  agents
  evaluation
  code_exec
  corpus

  voice --> interview
  voice --> agents
  interview --> agents
  interview --> code_exec
  interview --> corpus
  interview --> evaluation
  evaluation --> agents
  corpus --> agents
  identity
```

Arrows = "may call the public application facade of". No cycles allowed (import-linter enforces).

| Module | Owns |
|---|---|
| `identity` | Profiles, onboarding, consent, resume upload/parsing, JWT verification dependency, account deletion, gift codes |
| `interview` | Session lifecycle, `InterviewState`, phase machine, router (who speaks next), interrupt rules, transcript, checkpoints, capacity |
| `voice` | Pipecat pipeline assembly, SmallWebRTC signaling, Flux/Cartesia/OpenAI Pipecat services, custom frame processors, RTVI messages, TURN credential minting |
| `agents` | Persona definitions, prompt building, voice/pose mappings, PydanticAI agents for structured tasks, model config |
| `evaluation` | Silent Evaluator scoring, thought events, X-Ray report generation, Ghost Mode data, metrics (confidence, filler, pace) |
| `code_exec` | Problems, test cases, Piston client, run/submit, result formatting for LLM injection |
| `corpus` | Question bank, companies, RAG ingestion/retrieval (pgvector), community contributions + quality gate |

## 4. Critical path: one conversational turn

1. Flux emits `EagerEndOfTurn` (candidate probably done).
2. Router reads in-process `InterviewState` (state as of the previous completed turn) and decides the next speaker **once** (< 5 ms).
3. Speculative LLM call starts for that one agent with the eager transcript.
4. Flux emits:
   - `TurnResumed` → cancel speculation, discard.
   - `EndOfTurn` → if transcript unchanged (or semantically equal) commit speculative stream; otherwise restart LLM with final transcript.
5. LLM tokens stream into Cartesia with the agent's voice ID; audio frames go out over WebRTC.
6. RTVI message `agent.state` is sent the moment the route is committed (avatar starts "speaking" pose).
7. Off the critical path: transcript segment write, evaluator scoring task, thought event write, checkpoint.

Details: [VOICE_PIPELINE.md](VOICE_PIPELINE.md).

## 5. Data ownership

- **Supabase Auth** owns identities (`auth.users`). The backend never stores passwords.
- **Postgres** (via SQLAlchemy, accessed only by the backend) owns all app data. The browser never queries tables directly; Supabase JS is used only for auth.
- **Supabase Storage** holds resume PDFs (private bucket, backend-only access via service key).
- **No raw audio** is persisted anywhere.

## 6. Degradation model

| Failure | Detection | Behavior |
|---|---|---|
| Deepgram Flux connect fails | Pipecat service error / connect timeout 2 s | Retry once after 500 ms. If still failing: send `session.notice` (`stt_unavailable`), pause interview, offer retry or end-and-report. |
| Deepgram drops mid-session | Socket close event | Auto-reconnect (≤ 3 tries; as built Pipecat's websocket backoff is 1/2/2 s, see VOICE_PIPELINE §11.1). Candidate sees "reconnecting…" banner. |
| Cartesia timeout (> 2 s to first byte) | Pipecat TTS metrics/timeout | Retry once. If failing: send the agent text via RTVI `tts.fallback`; client speaks it with Web Speech API; banner "Using system voice — reduced quality". |
| OpenAI 5xx / timeout | SDK error | Retry with backoff 200/500/1200 ms (`LLM_RETRY_BACKOFF_S`, Retry-After capped by `LLM_RETRY_AFTER_CAP_S`). Then `session.notice` (`llm_unavailable`), agent avatar shows "thinking", session pauses; auto-resume on success of a health probe. |
| OpenAI 429 | SDK error | Same as above, honoring `Retry-After`. Log a cost/rate alert. |
| Piston crash/timeout (> 10 s) | HTTP error/timeout | Return `execution_failed` to UI ("re-submit when ready"). Tech Lead continues verbally. Container auto-restarts (`restart: unless-stopped`). |
| Postgres unavailable | Write-behind task error | Session continues (hot state is in memory). Writes queue in a bounded in-memory buffer (max 2,000 items) and retry every 5 s. If buffer overflows, drop oldest evaluator events first, never transcript. User notified at end if history incomplete. |
| WebRTC disconnect | Transport `on_client_disconnected` | Keep session alive 30 s. Client auto-reconnects with a new offer to the same session. After 30 s: final checkpoint, status `interrupted`. |
| Process crash | — | See §2.3. |

## 7. Observability

- **Logfire** (OpenTelemetry) for FastAPI, PydanticAI, HTTPX, SQLAlchemy spans and structured logs.
- Pipecat metrics enabled (`enable_metrics=True`, `enable_usage_metrics=True`): TTFB per service, token/character usage.
- Every turn logs a `turn_latency` record: `eager_eot_ts`, `eot_ts`, `llm_first_token_ts`, `tts_first_byte_ts`, `audio_out_ts`, `speculation_hit`.
- Latency stats are aggregated per session into `interview_sessions.latency_stats`.
- No transcript text in logs at INFO level (privacy). DEBUG only in local dev.

## 8. Environments

| Env | Frontend | Backend | DB |
|---|---|---|---|
| `local` | `pnpm dev` | `docker compose up` (server + piston + coturn) | Supabase project `mockos-dev` (or local Supabase CLI) |
| `prod` | Cloudflare Workers | EC2 via Docker Compose | Supabase project `mockos-prod` |

No staging environment (2-person team, free tiers). Preview deployments of the frontend on PRs are allowed and point to prod backend only for read-only pages; interview flows in previews use the dev backend if running.
