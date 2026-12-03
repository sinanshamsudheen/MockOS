# Open Questions

Decisions that need a human. Each entry records the simplest choice implemented so work could continue.

| # | Question | Implemented for now | Owner |
|---|---|---|---|
| OQ-1 | What is "default access"? PRD says gift codes give time-boxed access, DATABASE says `access_until` null = default access. | `access_until IS NULL` → allowed (default access); `access_until` in the past → `403 access_expired`. Redeeming extends from `max(now, access_until)`. | Product |
| OQ-2 | Initial LLM/TTS model names (ADR-014 says pick by TTFT benchmark). | Defaults in `shared/config.py`: `LLM_MODEL_SPOKEN=gpt-4.1-mini`, `LLM_MODEL_FAST=gpt-4.1-mini`, `LLM_MODEL_REPORT=gpt-4.1`, `CARTESIA_MODEL=sonic-2` (override via env). Replace after the Phase 1 benchmark. | Dev A |
| OQ-4 | Flux reconnect schedule: ARCHITECTURE §6 says 0.5/1/2 s; Pipecat's websocket loop does 1/2/2 s. | Accept Pipecat's loop (no subclass). | Dev A |
| OQ-5 | Stress Tester slur deny-list content. | Built-in personal-attribute/accent/appearance patterns; slur list empty, injectable via `extra_stress_deny_patterns` (not yet a Settings field). | Team |
| OQ-6 | Can a never-started (`created`) session be cancelled/expired? | `POST /end` returns 409 `session_not_live`; it stays `created` (daily limit bounds abuse). | Product |
| OQ-7 | Contribution decision `note` has no column. | Accepted in the request, not persisted. | Dev A |
| OQ-3 | Branch name: the task brief says `feat/backend`; the worktree branch is `sinanshamsudheen/build-mockos-backend-server`. | Work committed on the worktree branch. Rename/PR as preferred. | Team |
