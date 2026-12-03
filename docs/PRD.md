# MockOS — Product Requirements Document

| Field | Value |
|---|---|
| Version | v6.0 (supersedes PDF PRD v5.0) |
| Status | Approved for build |
| Team | 2 developers |
| Duration | 8 months (Dec 2026 → Jul 2027) |
| Market | Indian placement prep: FAANG, MANGO (Meta, Apple, Nvidia, Google, OpenAI), mass recruiters (TCS, Infosys, Wipro, Cognizant) |
| License | Platform code MIT; question banks, rubrics and session corpus proprietary |
| Tagline | Build a room. Not a chatbot. |

> **What changed from v5.0:** see [§12 Changes from v5.0](#12-changes-from-v50). Short version: ReadyPlayerMe → Avaturn (RPM shut down Jan 2026), LangGraph → PydanticAI + plain-Python router, Redis removed, LiveKit → Pipecat SmallWebRTC + coturn, Chroma → pgvector, Vercel → Cloudflare Workers, Railway → AWS EC2, offline-demo mode removed, speculation simplified to a single pre-warmed path.

---

## 1. Problem

Mock interview tools today are chatbots: one voice, one question at a time, no pressure, no panel dynamics, and feedback based on the LLM "vibe-checking" answers. Real placement interviews — especially in India — involve panels, interruptions, stress questions, live coding with hidden test cases, and company-specific patterns (TCS NQT is nothing like a Google onsite). Students have no realistic way to rehearse that.

## 2. Product vision

MockOS puts the candidate in a **virtual boardroom** with three AI interviewers who share one conversation, react to each other, and interrupt — plus an invisible evaluator that explains afterwards *why* every interviewer did what they did.

### 2.1 Differentiators

1. **Multi-agent panel** — Technical Lead, HR Manager, Stress Tester share one transcript; behavior is separated by strict per-agent mandates.
2. **Sub-800 ms voice loop** — Deepgram Flux turn detection + speculative LLM pre-warm + Cartesia streaming TTS.
3. **3D Smart Avatar Boardroom** — Avaturn avatars in React Three Fiber, pose-driven, state-clamped lip-sync, per-agent cloned voices. WebXR-ready (VR later).
4. **Ghost in the Machine** — post-session replay of the transcript with timestamped "thought bubbles" showing each agent's internal reasoning.
5. **Ground-truth coding evaluation** — code runs against hidden tests in a sandbox; the Technical Lead's follow-ups use real pass/fail data.
6. **India Moat** — company- and branch-specific question banks (CS, ECE, Mechanical) built largely from consented session data.

## 3. Users

| Persona | Need | Primary modes |
|---|---|---|
| CS final-year student targeting product companies | Hard DSA, system design, pressure handling | Full Panel, Company Mode (Amazon/Google), Blitz |
| Mass-recruiter aspirant (any branch) | TCS NQT / InfyTQ / Wipro NLTH / Cognizant GenC rounds, communication | Company Mode, Focus (HR) |
| ECE student | VLSI/RTL, Embedded C, CUDA + IT off-campus fallback | Branch Mode (ECE) |
| Mechanical student | Core aptitude + IT off-campus track | Branch Mode (Mech) |
| Junior (gift recipient) | Try the platform via a senior's gift | Any (time-boxed access) |

## 4. Scope

### 4.1 In scope (MVP → final demo)
- Voice-first interview with 3 speaking agents + 1 silent evaluator.
- 3D boardroom UI with avatars, active-speaker focus, live metrics sidebar.
- Coding round with Monaco editor and sandboxed execution.
- Interview modes (§5.2).
- X-Ray report and Ghost Mode replay.
- Company/branch question banks with RAG.
- Resume upload → question personalisation.
- Supabase Auth (Google + email magic link), consent capture.
- Shareable read-only report links (opt-in).

### 4.2 Non-goals
- Video of the candidate (no webcam analysis, no facial emotion detection).
- Storing raw audio recordings.
- Mobile-native apps. (Responsive web is enough; the 3D room targets desktop browsers.)
- Multi-region / horizontal scaling. One backend instance, 1–2 concurrent sessions.
- Fully offline demo mode (dropped in v6).
- VR in Phase 1–3. VR is a post-MVP extension; the scene MUST be built so WebXR can be added without rewrites (see [FRONTEND.md](FRONTEND.md#9-vr-readiness)).
- Payments. "Gift 2 weeks of access" uses gift codes, not money.

## 5. Functional requirements

Requirement IDs are referenced by tests and PRs.

### 5.1 Accounts & onboarding
- **FR-ACC-1** Sign up / sign in with Google or email magic link (Supabase Auth).
- **FR-ACC-2** Onboarding captures: name, branch (CS/ECE/Mech/Other), college, graduation year, target companies.
- **FR-ACC-3** Explicit, separate, revocable consent checkbox for corpus contribution: *"Your sessions, anonymized and stripped of PII, improve MockOS's India question bank."* Default **off**. Sessions without consent are never used for the corpus.
- **FR-ACC-4** Optional resume upload (PDF, ≤ 2 MB). Parsed into structured profile (skills, projects, experience) used to personalise questions.
- **FR-ACC-5** User can delete their account and all data (DPDP Act alignment — see [SECURITY.md](SECURITY.md#7-privacy)).

### 5.2 Interview modes
| ID | Mode | Agents | Duration | Notes |
|---|---|---|---|---|
| FR-MODE-1 | Full Panel | Tech + HR + Stress | 45–60 min | Phases: intro → DSA → coding → system design (CS only) → HR → closing |
| FR-MODE-2 | Focus | One agent | 15–20 min | Topic: DSA, HR, or System Design |
| FR-MODE-3 | Company | Per company profile | 30–45 min | Question bank + difficulty calibrated to company |
| FR-MODE-4 | Branch | Per branch profile | Configurable | CS / ECE (VLSI+CUDA) / Mech (core + IT) |
| FR-MODE-5 | Blitz | Tech + Stress | 20 min | Fast DSA, Stress Tester active from minute 1 |

### 5.3 Voice interaction
- **FR-VOICE-1** Full-duplex conversation; candidate speaks naturally, no push-to-talk.
- **FR-VOICE-2** Barge-in: candidate can interrupt any agent; agent audio stops within one audio frame of Flux `StartOfTurn`.
- **FR-VOICE-3** Stress Tester may interrupt the candidate only when all hold: `comfort_level > 0.85` for ≥ 2 consecutive completed turns, `stress_applied == False`, candidate not currently barging in.
- **FR-VOICE-4** Candidate barge-in always wins over agent-initiated interrupts (see [VOICE_PIPELINE.md](VOICE_PIPELINE.md#4-interrupt-arbiter)).
- **FR-VOICE-5** Each speaking agent has a distinct cloned Cartesia voice.
- **FR-VOICE-6** Prolonged silence (configurable, default 8 s) triggers a gentle HR "breather" prompt; never a Stress Tester interrupt.
- **FR-VOICE-7** Live captions of both sides are shown in the UI.

### 5.4 Boardroom UI
- **FR-UI-1** 3D perspective table: three avatars on the far arc, candidate POV at the near end. FOV 60°, slight downward tilt.
- **FR-UI-2** Active speaker: key light on the speaking avatar, others dimmed to 60 %; camera eases to frame the speaker over 300 ms.
- **FR-UI-3** Poses per agent: `idle`, `thinking`, `skeptical`, `impressed`, `aggressive` (subset per persona, see [AI_AGENTS.md](AI_AGENTS.md)). Backend event → pose transition start < 100 ms.
- **FR-UI-4** State-clamped amplitude lip-sync (mouth movement scaled by current pose).
- **FR-UI-5** Name plates under each avatar.
- **FR-UI-6** Live metrics sidebar: Confidence, Clarity, Technical Accuracy — updated after each candidate turn.
- **FR-UI-7** Degradation banners (e.g. "Using system voice — reduced quality").

### 5.5 Coding round
- **FR-CODE-1** Monaco editor panel opens when the Technical Lead enters the coding phase.
- **FR-CODE-2** Languages: Python, Java, C++, C, JavaScript, Go.
- **FR-CODE-3** "Run" executes against visible sample tests; "Submit" executes against hidden tests.
- **FR-CODE-4** Results are injected into the Technical Lead's context as structured data; follow-ups MUST reference actual failures.
- **FR-CODE-5** Execution must not block the conversation; if slow, the agent says "evaluating your code…" and continues.

### 5.6 Silent Evaluator
- **FR-EVAL-1** After every candidate turn, asynchronously score: technical accuracy, communication clarity, completeness → composite `answer_quality_score`, plus updated `comfort_level`.
- **FR-EVAL-2** Emit structured "thought" events for every agent decision (route chosen, interrupt fired/deferred, pivot reasons) with session timestamps.
- **FR-EVAL-3** Never on the critical audio path; never speaks; no avatar.

### 5.7 X-Ray report (post-session)
- **FR-XRAY-1** Annotated transcript: each candidate answer tagged green / yellow / red.
- **FR-XRAY-2** Metrics: Confidence score (pauses, hesitations, rate variance from word timestamps), filler-word count (inline highlighted), technical accuracy %, pace (wpm, target 120–150).
- **FR-XRAY-3** Six-axis competency radar: Technical Depth, Problem Decomposition, Communication Clarity, Pressure Handling, Cultural Fit, Structured Thinking — vs. a company profile baseline.
- **FR-XRAY-4** Moment of Loss card: largest single-turn drop in quality score, the exact sentence, and the next agent action.
- **FR-XRAY-5** Report generated within 60 s of session end; UI shows progress until ready.
- **FR-XRAY-6** Opt-in shareable read-only link (random token, revocable).

### 5.8 Ghost Mode
- **FR-GHOST-1** Scrollable transcript timeline with thought bubbles anchored above the relevant agent at the exact timestamp.
- **FR-GHOST-2** Filter by agent; jump to Moment of Loss.
- **FR-GHOST-3** Coverage: 100 % of Stress Tester interrupts and ≥ 90 % of quality drops > 0.25 annotated.
- It is a **transcript + JSON event overlay**, not media sync. No audio replay.

### 5.9 India Moat (corpus)
- **FR-CORP-1** Bootstrap corpus (Months 1–3): curated interview experiences tagged by company, role, year, round, branch. See [RAG.md](RAG.md#2-sources-and-legality) for allowed sources.
- **FR-CORP-2** Session-derived corpus from consenting users only, PII-stripped before storage in corpus tables.
- **FR-CORP-3** Sessions from users who later report "placed" are flagged `verified_by_placed_candidate`.
- **FR-CORP-4** Community contributions: "Just had a real interview? Upload the questions you remember. Gift 2 weeks of Full Panel to a junior." LLM quality gate scores completeness/specificity; low scores → manual review queue.
- **FR-CORP-5** Coverage targets (see table below).

| Company / Track | Focus | Branches |
|---|---|---|
| TCS NQT | Aptitude, verbal, programming logic, DSA easy–med | CS, ECE, Mech |
| Infosys InfyTQ | Python/Java fundamentals, pseudocode, puzzle DSA | CS, ECE |
| Wipro NLTH / Cognizant GenC | Aptitude, DSA medium, communication | CS, ECE, Mech |
| Amazon India | Leadership Principles (deep), DSA hard, system design | CS |
| Google India | CS fundamentals, algorithms, system design | CS |
| Meta | Scale systems, product sense, coding speed | CS |
| Nvidia | CUDA, parallel computing, GPU architecture, VLSI | ECE, CS |
| OpenAI | ML theory, research taste, Python, model reasoning | CS (research) |
| Apple | Privacy-first design, HW–SW integration, Swift | CS, ECE |
| ECE path | VLSI/RTL, Embedded C, CUDA, DSP + IT off-campus | ECE |
| Mech path | Core engineering aptitude + IT off-campus | Mech |

### 5.10 Admin (minimal)
- **FR-ADM-1** Admin role (flag on profile) can review the contribution queue, edit question bank entries, view latency dashboards. Simple internal pages; no fancy UI.

## 6. Non-functional requirements

| ID | Requirement | Target |
|---|---|---|
| NFR-LAT-1 | Voice latency P50 (Flux EndOfTurn → first TTS audio byte sent) | < 800 ms |
| NFR-LAT-2 | Voice latency P95 | < 1500 ms |
| NFR-LAT-3 | Router decision (in-process) | < 5 ms |
| NFR-LAT-4 | Backend avatar event → client pose transition start | < 100 ms |
| NFR-LAT-5 | Code execution round-trip (same host) | ≤ 200 ms typical, non-blocking always |
| NFR-CAP-1 | Concurrent sessions | 2 (hard limit, configurable) |
| NFR-REL-1 | A single third-party failure degrades, never kills, a session | See [ARCHITECTURE.md](ARCHITECTURE.md#6-degradation-model) |
| NFR-SEC-1 | No secrets in repo, images or client bundles | Enforced in CI |
| NFR-PRIV-1 | No raw audio stored; corpus only from consenting users, PII-stripped | — |
| NFR-COST-1 | Total API + infra spend over 8 months | Track monthly; budget set by team |
| NFR-A11Y-1 | Captions always available; all non-3D UI keyboard accessible | — |

## 7. Success metrics (final demo)

| Metric | Target |
|---|---|
| Voice latency P50 / P95 | < 800 ms / < 1500 ms, documented benchmark |
| Code evaluation accuracy | ≥ 90 % of failing-test logic errors correctly referenced by Technical Lead |
| Stress Tester trigger accuracy | Fires within 1 utterance of threshold breach (when allowed) |
| Ghost Mode coverage | 100 % of Stress interrupts; ≥ 90 % of quality drops |
| Persona distinctness | Persona drift eval passes (see [TESTING.md](TESTING.md#2-persona-evals)) |
| Lip-sync coherence | 5-person study, 25 ratings, ≥ 80 % "natural" |
| Session corpus | ≥ 500 consented sessions by Month 8 |
| Community contributions | ≥ 50 verified experiences across ≥ 8 companies |

## 8. Key user flows

1. **First interview:** Landing → Sign in → Onboarding (+ consent, optional resume) → Choose mode/company → Mic check → Boardroom → Interview → End → "Generating report" → X-Ray → Ghost Mode.
2. **Coding round:** Tech Lead announces problem → editor opens with statement + starter code → candidate talks while coding → Run (samples) → Submit (hidden) → Tech Lead follows up on failures/complexity.
3. **Contribution:** Dashboard banner → paste remembered questions + company/round → quality gate → gift code generated for a junior.

## 9. Constraints

- Two developers; every phase has a hard gate ([ROADMAP.md](ROADMAP.md)). Phase 1 voice-loop gate MUST pass before any 3D/avatar code.
- Free/low-cost tiers wherever possible (Supabase free, Cloudflare free, single EC2).
- Supabase free projects pause after a week of inactivity — keep a scheduled health ping and check before demos.

## 10. Risks

| Risk | Severity | Mitigation |
|---|---|---|
| Persona bleed in long sessions | High | Strict mandates, per-turn system prompt swap, persona drift evals in CI |
| Latency budget blown by US-hosted APIs from India | High | Phase 1 benchmark EC2 in `ap-south-1` vs `us-east-1`; pick the winner |
| Barge-in / agent-interrupt race | High | InterruptArbiter with single in-process lock; candidate always wins |
| Scope creep (2 devs) | High | Phase gates; Ghost Mode, VR, visemes are additive |
| Avatar blendshape incompatibility | Medium | Day-1 check of one Avaturn export for required morph targets |
| Speculative token waste | Medium | Single-path speculation, cheap model, confidence gate |
| Piston latency/instability | Medium | Same-host Docker network, async, retries, non-blocking UX |
| Supabase free tier limits (500 MB DB, inactivity pause) | Medium | Retention policy, compact word-timestamp storage, health ping |
| Corpus scraping ToS/legal | Medium | Only allowed sources; see [RAG.md](RAG.md#2-sources-and-legality) |
| Campus networks blocking WebRTC | Medium | coturn on 443/TCP with ephemeral credentials |
| Avatar vendor shutdown (as happened with RPM) | Low | GLB files are stored in our repo/assets; no runtime dependency on vendor |

## 11. Out-of-scope ideas (parking lot)
- VR mode via WebXR (first post-MVP item).
- Full 15-viseme lip-sync from TTS phoneme/timestamp stream (Phase 4 stretch).
- Group mock interviews (multiple candidates).
- Recruiter-side dashboards.

## 12. Changes from v5.0

| Area | v5.0 | v6.0 | Why |
|---|---|---|---|
| Avatars | ReadyPlayerMe | **Avaturn** GLB + Mixamo animations | RPM shut down 31 Jan 2026 |
| Orchestration | LangGraph | **Plain-Python router** (+ optional `pydantic-graph`) | Router is a small deterministic state machine; less overhead |
| Structured LLM work | — | **PydanticAI** (+ `pydantic-evals`) | Typed outputs, validation retries, evals |
| Spoken LLM turns | LangGraph → LLM | **Pipecat OpenAI LLM service** | Native streaming into TTS + interruption handling |
| Hot/persistent state | asyncio + Redis write-behind | asyncio + **Postgres** write-behind | Single process; Redis added a network hop for no benefit |
| Transport | LiveKit | **Pipecat SmallWebRTC + coturn** | Direct browser↔server, no SFU hop, no quota caps, free |
| Vector DB | Chroma | **pgvector on Supabase** | One fewer service |
| Frontend hosting | Vercel | **Cloudflare Workers** (Next.js) | Team choice |
| Backend hosting | Railway/Render | **AWS EC2** (Docker Compose) | Piston needs privileged containers |
| IaC / CI | — | **Terragrunt + OpenTofu**, **GitHub Actions**, **AWS Secrets Manager** | Reproducible infra & deploys |
| Offline demo | Whisper + Ollama + Kokoro | **Removed** | Team decision |
| Speculation | Dual-path pre-warm | **Single-path** pre-warm (route decided from previous-turn state) | Half the tokens, simpler; see [DECISIONS.md](DECISIONS.md) ADR-009 |
| LLM model names | GPT-4.1 / 4.1 mini | **Config-driven** (`LLM_MODEL_SPOKEN`, `LLM_MODEL_FAST`) | Models change; pick lowest-TTFT non-reasoning model by benchmark |
