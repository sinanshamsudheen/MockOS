"""Thresholds come from Settings (ADR-014): the config value object maps every rule value."""

from mockos.modules.interview.application.config import InterviewConfig
from mockos.shared.config import Settings


def test_from_settings_maps_stress_and_silence_thresholds() -> None:
    """FR-VOICE-3 / FR-VOICE-6: stress and silence thresholds are read from Settings."""
    settings = Settings(
        APP_ENV="test",
        _env_file=None,  # type: ignore[call-arg]
        STRESS_COMFORT_THRESHOLD=0.9,
        STRESS_CONSECUTIVE_TURNS=3,
        STRESS_LONG_ANSWER_MS=60_000,
        SILENCE_NUDGE_MS=6_000,
        SILENCE_SKIP_MS=20_000,
    )
    config = InterviewConfig.from_settings(settings)
    assert config.rules.stress_comfort_threshold == 0.9
    assert config.rules.stress_consecutive_turns == 3
    assert config.rules.stress_long_answer_ms == 60_000
    assert config.rules.silence_nudge_ms == 6_000
    assert config.rules.silence_skip_ms == 20_000


def test_from_settings_maps_capacity_and_budgets() -> None:
    """NFR-CAP-1 / NFR-COST-1: capacity, daily limit and budgets are read from Settings."""
    settings = Settings(
        APP_ENV="test",
        _env_file=None,  # type: ignore[call-arg]
        MAX_CONCURRENT_SESSIONS=4,
        SESSIONS_PER_USER_PER_DAY=5,
        SESSION_LLM_TOKEN_BUDGET=1000,
        SESSION_TTS_CHAR_BUDGET=500,
    )
    config = InterviewConfig.from_settings(settings)
    assert config.max_concurrent_sessions == 4
    assert config.sessions_per_user_per_day == 5
    assert config.llm_token_budget == 1000
    assert config.tts_char_budget == 500
    assert config.models["spoken"] == settings.LLM_MODEL_SPOKEN
