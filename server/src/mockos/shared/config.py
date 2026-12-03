"""Application settings (pydantic-settings).

Sources, highest priority first: init kwargs, environment, ``.env`` (local only),
AWS Secrets Manager JSON (when ``SECRETS_ID`` is set), field defaults.

Non-secret tunables (model names, voice IDs, thresholds, limits) have defaults here
and may be overridden by env vars. Secrets have no defaults.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import (
    AWSSecretsManagerSettingsSource,
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # --- environment -------------------------------------------------------------
    APP_ENV: Literal["local", "test", "prod"] = "local"
    SECRETS_ID: str | None = None
    AWS_REGION: str | None = None
    MAINTENANCE_MODE: bool = False
    CORS_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    FRONTEND_URL: str = "http://localhost:3000"
    LOG_TRANSCRIPTS: bool = False  # DEBUG-only, local dev

    # --- secrets (no defaults) -----------------------------------------------------
    DATABASE_URL: SecretStr | None = None
    SUPABASE_URL: str | None = None
    SUPABASE_SERVICE_ROLE_KEY: SecretStr | None = None
    SUPABASE_JWKS_URL: str | None = None
    OPENAI_API_KEY: SecretStr | None = None
    DEEPGRAM_API_KEY: SecretStr | None = None
    CARTESIA_API_KEY: SecretStr | None = None
    TURN_SHARED_SECRET: SecretStr | None = None
    LOGFIRE_TOKEN: SecretStr | None = None

    # --- auth ----------------------------------------------------------------------
    JWT_AUDIENCE: str = "authenticated"
    JWT_ISSUER: str | None = None  # defaults to f"{SUPABASE_URL}/auth/v1"
    JWT_ALGORITHMS: list[str] = Field(default_factory=lambda: ["ES256", "RS256"])
    JWKS_CACHE_TTL_S: int = 600

    # --- database ------------------------------------------------------------------
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    DB_STATEMENT_CACHE_SIZE: int | None = None  # set 0 for the transaction pooler

    # --- models (ADR-014: never hardcode model names in code) ----------------------
    LLM_MODEL_SPOKEN: str = "gpt-4.1-mini"
    LLM_MODEL_FAST: str = "gpt-4.1-mini"
    LLM_MODEL_REPORT: str = "gpt-4.1"
    EMBEDDING_MODEL: str = "text-embedding-3-small"
    EMBEDDING_DIMENSIONS: int = 1536
    DEEPGRAM_FLUX_MODEL: str = "flux-general-en"
    CARTESIA_MODEL: str = "sonic-2"
    VOICE_ID_TECH: str = ""
    VOICE_ID_HR: str = ""
    VOICE_ID_STRESS: str = ""
    STRUCTURED_LLM_RETRIES: int = 2
    LLM_RETRY_BACKOFF_S: list[float] = Field(default_factory=lambda: [0.2, 0.5, 1.2])
    LLM_RETRY_AFTER_CAP_S: float = 60.0  # bound on a server-requested Retry-After

    # --- voice / turn-taking -------------------------------------------------------
    FLUX_EAGER_EOT_THRESHOLD: float = 0.55
    FLUX_EOT_THRESHOLD: float = 0.7
    FLUX_EOT_TIMEOUT_MS: int = 5000
    FLUX_KEYTERMS: list[str] = Field(
        default_factory=lambda: ["memoization", "Dijkstra", "trie", "hashmap", "big O"]
    )
    SPECULATION_MIN_CONFIDENCE: float = 0.7
    SPECULATION_MAX_FILLER_APPEND: int = 3
    AUDIO_IN_SAMPLE_RATE: int = 16000
    STT_CONNECT_TIMEOUT_S: float = 2.0
    TTS_FIRST_BYTE_TIMEOUT_S: float = 2.0
    SILENCE_NUDGE_MS: int = 8000
    SILENCE_SKIP_MS: int = 30000
    BARGE_IN_OVERLAP_MS: int = 1000
    SPOKEN_MAX_WORDS: int = 60
    INTERVIEW_HISTORY_TURNS: int = 40  # shared-transcript window passed to spoken turns

    # --- interview rules -------------------------------------------------------------
    STRESS_COMFORT_THRESHOLD: float = 0.85
    STRESS_CONSECUTIVE_TURNS: int = 2
    STRESS_LONG_ANSWER_MS: int = 75000
    COMFORT_EMA_ALPHA: float = 0.5
    QUALITY_DROP_THRESHOLD: float = 0.25
    WEIGHT_TECHNICAL: float = 0.45
    WEIGHT_CLARITY: float = 0.30
    WEIGHT_COMPLETENESS: float = 0.25
    WEIGHT_COMFORT_QUALITY: float = 0.6
    WEIGHT_COMFORT_ACOUSTIC: float = 0.4
    COLOR_GREEN_MIN: float = 0.7
    COLOR_YELLOW_MIN: float = 0.4

    # --- capacity / abuse ------------------------------------------------------------
    MAX_CONCURRENT_SESSIONS: int = 2
    SESSIONS_PER_USER_PER_DAY: int = 3
    SESSION_GRACE_MS: int = 300_000
    RECONNECT_GRACE_S: int = 30
    RESUME_MAX_CHECKPOINT_AGE_S: int = 30
    CAPACITY_RETRY_AFTER_S: int = 60
    SESSION_LLM_TOKEN_BUDGET: int = 200_000
    SESSION_TTS_CHAR_BUDGET: int = 60_000
    RATE_LIMIT_SESSIONS: str = "10/hour"
    RATE_LIMIT_CODE: str = "30/minute"
    RATE_LIMIT_CONTRIBUTIONS: str = "10/hour"
    RATE_LIMIT_SHARE_VIEWS: str = "60/minute"

    # --- background work -------------------------------------------------------------
    BACKGROUND_TASK_CONCURRENCY: int = 8
    WRITE_BEHIND_BUFFER_MAX: int = 2000
    WRITE_BEHIND_RETRY_S: float = 5.0
    REPORT_DEADLINE_S: int = 60
    MAINTENANCE_JOB_INTERVAL_S: int = 86_400  # retention sweeps
    CHECKPOINT_RETENTION_DAYS: int = 7
    RESUME_RETENTION_DAYS: int = 180

    # --- TURN / ICE ------------------------------------------------------------------
    TURN_HOST: str = "localhost"
    TURN_PORT: int = 3478
    TURNS_PORT: int = 5349
    TURN_TTL_S: int = 7200

    # --- code execution --------------------------------------------------------------
    PISTON_URL: str = "http://piston:2000"
    PISTON_TIMEOUT_S: float = 15.0
    PISTON_RUN_TIMEOUT_MS: int = 3000
    PISTON_COMPILE_TIMEOUT_MS: int = 10000
    PISTON_MEMORY_LIMIT_BYTES: int = 256 * 1024 * 1024
    CODE_MAX_SOURCE_BYTES: int = 64 * 1024
    CODE_OUTPUT_TRUNCATE_BYTES: int = 4096
    CODE_CONCURRENCY: int = 4
    CODE_MIN_INTERVAL_S: float = 2.0
    CODE_SYNC_WAIT_S: float = 1.5
    CODE_SCALE_REPEATS: int = 3
    CODE_SCALING_LINEAR_MAX: float = 1.3  # log-log slope below this: linear-ish
    CODE_SCALING_NLOGN_MAX: float = 1.7  # up to this: n log n-ish; above: quadratic or worse

    # --- identity --------------------------------------------------------------------
    RESUME_MAX_BYTES: int = 2 * 1024 * 1024
    RESUME_BUCKET: str = "resumes"
    GIFT_CODE_DAYS: int = 14
    GIFT_CODE_VALID_DAYS: int = 90

    # --- corpus ----------------------------------------------------------------------
    RAG_TOP_K: int = 5
    RAG_MAX_SNIPPETS: int = 3
    RAG_MIN_COMPANY_QUESTIONS: int = 20
    RAG_DEDUPE_SIMILARITY: float = 0.92
    RAG_EXCLUDE_ASKED_DAYS: int = 30
    RAG_HINT_CACHE_SIZE: int = 256
    EMBEDDING_BATCH_SIZE: int = 100
    CONTRIBUTION_ACCEPT_MIN: float = 0.6
    CONTRIBUTION_REJECT_BELOW: float = 0.4

    # --- evaluation ------------------------------------------------------------------
    FILLER_WORDS: list[str] = Field(
        default_factory=lambda: [
            "um",
            "uh",
            "erm",
            "like",
            "you know",
            "basically",
            "actually",
            "matlab",
            "so",
            "yeah",
            "kind of",
            "sort of",
        ]
    )
    HEDGING_PHRASES: list[str] = Field(
        default_factory=lambda: ["i think", "maybe", "probably", "i guess", "not sure"]
    )
    PACE_TARGET_MIN_WPM: int = 120
    PACE_TARGET_MAX_WPM: int = 150
    PAUSE_MIN_MS: int = 700

    @property
    def jwt_issuer(self) -> str | None:
        if self.JWT_ISSUER:
            return self.JWT_ISSUER
        if self.SUPABASE_URL:
            return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1"
        return None

    @property
    def jwks_url(self) -> str | None:
        if self.SUPABASE_JWKS_URL:
            return self.SUPABASE_JWKS_URL
        if self.SUPABASE_URL:
            return f"{self.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
        return None

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        sources: list[PydanticBaseSettingsSource] = [init_settings, env_settings, dotenv_settings]
        secret_id = os.environ.get("SECRETS_ID")
        if secret_id:
            sources.append(
                AWSSecretsManagerSettingsSource(
                    settings_cls, secret_id, region_name=os.environ.get("AWS_REGION")
                )
            )
        return tuple(sources)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
