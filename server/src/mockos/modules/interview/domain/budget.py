"""Per-session LLM token and TTS character budgets (NFR-COST-1, SECURITY.md §3)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TurnBudget:
    llm_token_limit: int
    tts_char_limit: int
    llm_tokens: int = 0
    tts_chars: int = 0
    exceeded: bool = False

    def add(self, *, llm_tokens: int = 0, tts_chars: int = 0) -> bool:
        """Add usage. Returns True only on the call that first exceeds a limit."""
        if llm_tokens < 0 or tts_chars < 0:
            raise ValueError("usage must be non-negative")
        self.llm_tokens += llm_tokens
        self.tts_chars += tts_chars
        if self.exceeded:
            return False
        if self.llm_tokens > self.llm_token_limit or self.tts_chars > self.tts_char_limit:
            self.exceeded = True
            return True
        return False
