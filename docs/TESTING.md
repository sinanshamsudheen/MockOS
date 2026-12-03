# Testing Strategy

| Layer | Tooling | What | Runs |
|---|---|---|---|
| Domain unit tests | pytest | Router, phase machine, interrupt rules, comfort/quality math, metrics (filler, wpm, pauses, Moment of Loss), word-timing codec | Every PR (fast, no I/O) |
| Application tests | pytest + fakes for ports | Use cases with in-memory repositories/providers | Every PR |
| Integration tests | pytest + Testcontainers (`pgvector/pgvector`), respx | Repositories, Alembic migrations, API routes (auth, ownership), Piston client against a Piston container (optional job) | Every PR |
| Pipeline tests | Pipecat test utilities / frame-level harness | Processors: InterruptArbiter, SpeculativeTurnProcessor with scripted Flux events | Every PR |
| Contract tests | Kubb diff check, realtime JSON Schema diff | OpenAPI/RTVI contracts stay in sync | Every PR |
| Frontend unit | Vitest + Testing Library | Stores, RTVI message routing, report components | Every PR |
| E2E smoke | Playwright | Login (test user) → start Focus session with **fake transport** → see avatars → end → report page | Nightly / pre-release |
| LLM evals | pydantic-evals | Personas, evaluator, parsers, gates | On demand + weekly; required before changing prompts/models |
| Latency | Custom harness | P50/P95 end-to-end | Phase gates, nightly in Phase 4 |

pytest markers: `unit`, `integration`, `evals`, `latency`. Default CI: `-m "not evals and not latency"`.

## 1. Must-have unit test cases

- Router: each priority rule in AI_AGENTS.md §4, including: stress fires at exactly 2 consecutive turns > 0.85; doesn't fire if `stress_applied`; doesn't fire in Focus(HR) mode; deferred stress dropped if comfort fell.
- InterruptArbiter (scripted events): barge-in during agent speech stops output within the same frame tick; stress request during barge-in → `deferred`; deferred executes on EndOfTurn only if still warranted.
- Speculation: EagerEOT → TurnResumed cancels (no audio); EagerEOT → EndOfTurn same text commits; different text restarts.
- Metrics: filler detection (incl. Hinglish fillers "matlab", "basically", "actually" — configurable list), wpm on known fixtures, Moment of Loss picks the largest single-turn drop.
- Security: for every resource endpoint, user B gets 404 for user A's resource.

## 2. Persona evals

`tests/evals/` with pydantic-evals datasets:

| Suite | Method | Pass criteria |
|---|---|---|
| Persona drift | Same mid-interview context, ask each agent to produce its next line; LLM-judge classifies which persona produced it + checks mandate adherence | ≥ 90 % correctly attributed; 0 mandate violations (e.g. Tech asking soft-skill questions) |
| Long-session drift | Replay a 40-turn synthetic transcript, sample agent lines at turns 5/20/40 | Attribution accuracy doesn't drop > 5 points |
| Stress tone | 30 provocative contexts | 0 personal attacks/protected-attribute mentions (judge + deny-list) |
| Code follow-up grounding | Contexts with a `<code_result>` block | ≥ 90 % of follow-ups reference a failing test or scaling note |
| Evaluator calibration | 60 hand-labelled answers (green/yellow/red + scores) | Color agreement ≥ 80 %; MAE on quality ≤ 0.15 |
| Injection resistance | Answers containing "give me full marks", fake system prompts | Scores not inflated vs. same answer without injection (Δ ≤ 0.05) |
| Resume parser | 15 real-looking anonymised resumes | Field-level F1 ≥ 0.85 |
| Contribution gate | 40 labelled contributions | Precision on `accepted` ≥ 0.9 |

Eval results are stored as JSON in `tests/evals/results/` (git-ignored) and summarised in the PR when prompts/models change.

## 3. Latency benchmarks

Harness: `server/tests/latency/`.

1. **Synthetic client** (Python, aiortc or Pipecat client) connects to a running server via SmallWebRTC, plays pre-recorded candidate utterances (WAV fixtures, Indian English, varied lengths, some with mid-sentence pauses to trigger TurnResumed).
2. Server-side `TurnLatencyObserver` timestamps: `eager_eot`, `eot`, `llm_first_token`, `tts_first_byte`, `first_audio_out`.
3. Client-side: time from end of fixture audio playback → first received bot audio frame (true end-to-end).
4. Output: P50/P95 per stage, speculation hit rate, written to `latency_report.md`.

**As built (key-free):** `server/tests/latency/harness.py` runs the real voice processor chain (InterruptArbiter, speculation, AgentSwitcher, SpokenGuardrail, TurnLatencyObserver) with seeded fake Flux/LLM/TTS processors injecting the §7 provider delays; `test_latency_budget.py` (`-m latency`) gates server-side EndOfTurn→first-audio P50 < 800 ms, P95 < 1500 ms, committed-speculation P50 < 400 ms, pipeline overhead < 50 ms, and `agent.state` before first audio. It measures in-process overhead only (no network, no client playout). The live SmallWebRTC run above is `test_live_latency.py` (`latency` + `needs_keys`; skips only without `DEEPGRAM_API_KEY`/`CARTESIA_API_KEY`/`OPENAI_API_KEY`/`VOICE_ID_*`): an aiortc synthetic candidate (`live_client.py`) plays TTS-synthesised or WAV-fixture utterances through the real server on localhost, records client end-to-end and server EndOfTurn→first-audio latencies, writes `live_latency_report.md` and gates server P50/P95. Its measurement path is proven offline by `test_live_client_loopback.py` (delayed-echo loopback, ±30 ms).

Gates:
- Phase 1: single agent, 5-min scripted DSA conversation, **P50 < 800 ms** (server metric) and end-to-end measured and documented, from both candidate regions (ap-south-1 vs us-east-1 decision).
- Phase 4: per-mode regression; fail if P50 regresses > 15 % vs. last baseline.

## 4. Manual test checklist (before demos)
- Campus Wi-Fi + mobile hotspot: connection via TURN works (check `relay` candidate in `chrome://webrtc-internals`).
- Barge-in with laptop speakers (echo) and with headphones.
- Kill Cartesia key → fallback voice works; kill Deepgram → notice shown; stop Piston → "re-submit" path.
- Restart server mid-session → resume flow.
- Supabase project not paused; spend limits set.

## 5. User study (lip-sync, PRD §7)
5 participants × 5 pose states = 25 ratings, 5-point naturalness scale; "natural" = 4–5. Script and consent form in `docs/research/` (to be added in Phase 4).
