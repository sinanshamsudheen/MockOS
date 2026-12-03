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
| OQ-8 | Share view (`GET /share/{token}`) returns the Moment of Loss card, which quotes the candidate's exact sentence. API.md includes it; SECURITY §1 says no PII beyond first name. | Implemented as API.md specifies (metrics, radar, Moment of Loss, narrative; transcript excluded). Product to decide whether to redact or drop the quote on public views. | Product |
| OQ-9 | Retroactive "placed" flagging: RAG §3 suggests lazy ingestion so placements reported later can verify a session. | Ingestion runs when the report is ready; `verified` is fixed at that point. No retroactive path. | Product |
| OQ-10 | Write-behind head-of-line blocking: a permanently failing write (not an account deletion) is retried at the head and stalls later writes. | Only deleted-account sessions are discarded (`discard_session`). Classifying permanent errors vs. transient ones is left open. | Dev A |
| OQ-11 | `LOG_TRANSCRIPTS` is declared in Settings but nothing reads it. | Left unused. Remove it or wire it to a DEBUG-only transcript log. | Dev A |
| OQ-12 | `VOICE_ID_TECH/HR/STRESS` default to empty strings, so a misconfigured prod deploy would speak with no voice. | Startup does not refuse. Set the three IDs in the prod secret; a startup check is a follow-up. | Dev A |
| OQ-13 | Exception tracebacks from SDKs (PydanticAI, Pipecat) may embed model input in the exception message. DB errors are covered by `hide_parameters`; resume parsing logs only the exception type. | Not audited further. Review before enabling DEBUG logging in prod. | Dev A |
