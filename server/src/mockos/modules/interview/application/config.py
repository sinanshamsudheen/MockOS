"""Frozen configuration value object for the interview service, built from ``Settings``.

Nothing here is a hardcoded threshold: every value comes from ``Settings`` (ADR-014).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from mockos.modules.interview.domain.rules import RulesConfig
from mockos.shared.config import Settings


class InterviewConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    rules: RulesConfig
    comfort_alpha: float = Field(default=0.5, gt=0, le=1)
    max_concurrent_sessions: int = Field(ge=1)
    capacity_retry_after_s: int = Field(ge=0)
    sessions_per_user_per_day: int = Field(ge=1)
    maintenance_mode: bool
    session_grace_ms: int = Field(ge=0)
    reconnect_grace_s: float = Field(ge=0)
    resume_max_checkpoint_age_s: int = Field(ge=0)
    checkpoint_retention_days: int = Field(ge=0)
    write_behind_buffer_max: int = Field(ge=1)
    write_behind_retry_s: float = Field(ge=0)
    llm_token_budget: int = Field(ge=1)
    tts_char_budget: int = Field(ge=1)
    turn_ttl_s: int = Field(ge=1)
    rag_top_k: int = Field(ge=1, le=20)
    rag_max_snippets: int = Field(ge=0)
    # TODO(decision): not a Settings field yet; would need INTERVIEW_HISTORY_TURNS.
    history_turns: int = Field(default=40, ge=1)
    models: dict[str, str]

    @classmethod
    def from_settings(cls, settings: Settings) -> InterviewConfig:
        return cls(
            comfort_alpha=settings.COMFORT_EMA_ALPHA,
            rules=RulesConfig(
                stress_comfort_threshold=settings.STRESS_COMFORT_THRESHOLD,
                stress_consecutive_turns=settings.STRESS_CONSECUTIVE_TURNS,
                stress_long_answer_ms=settings.STRESS_LONG_ANSWER_MS,
                silence_nudge_ms=settings.SILENCE_NUDGE_MS,
                silence_skip_ms=settings.SILENCE_SKIP_MS,
            ),
            max_concurrent_sessions=settings.MAX_CONCURRENT_SESSIONS,
            capacity_retry_after_s=settings.CAPACITY_RETRY_AFTER_S,
            sessions_per_user_per_day=settings.SESSIONS_PER_USER_PER_DAY,
            maintenance_mode=settings.MAINTENANCE_MODE,
            session_grace_ms=settings.SESSION_GRACE_MS,
            reconnect_grace_s=settings.RECONNECT_GRACE_S,
            resume_max_checkpoint_age_s=settings.RESUME_MAX_CHECKPOINT_AGE_S,
            checkpoint_retention_days=settings.CHECKPOINT_RETENTION_DAYS,
            write_behind_buffer_max=settings.WRITE_BEHIND_BUFFER_MAX,
            write_behind_retry_s=settings.WRITE_BEHIND_RETRY_S,
            llm_token_budget=settings.SESSION_LLM_TOKEN_BUDGET,
            tts_char_budget=settings.SESSION_TTS_CHAR_BUDGET,
            turn_ttl_s=settings.TURN_TTL_S,
            rag_top_k=settings.RAG_TOP_K,
            rag_max_snippets=settings.RAG_MAX_SNIPPETS,
            models={
                "spoken": settings.LLM_MODEL_SPOKEN,
                "fast": settings.LLM_MODEL_FAST,
                "report": settings.LLM_MODEL_REPORT,
                "embedding": settings.EMBEDDING_MODEL,
            },
        )
