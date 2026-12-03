# Open Questions

Decisions that need a human. Each entry records the simplest choice implemented so work could continue.

| # | Question | Implemented for now | Owner |
|---|---|---|---|
| OQ-1 | What is "default access"? PRD says gift codes give time-boxed access, DATABASE says `access_until` null = default access. | `access_until IS NULL` → allowed (default access); `access_until` in the past → `403 access_expired`. Redeeming extends from `max(now, access_until)`. | Product |
| OQ-2 | Initial LLM/TTS model names (ADR-014 says pick by TTFT benchmark). | Defaults in `shared/config.py`: `LLM_MODEL_SPOKEN=gpt-4.1-mini`, `LLM_MODEL_FAST=gpt-4.1-mini`, `LLM_MODEL_REPORT=gpt-4.1`, `CARTESIA_MODEL=sonic-2` (override via env). Replace after the Phase 1 benchmark. | Dev A |
| OQ-3 | Branch name: the task brief says `feat/backend`; the worktree branch is `sinanshamsudheen/build-mockos-backend-server`. | Work committed on the worktree branch. Rename/PR as preferred. | Team |
