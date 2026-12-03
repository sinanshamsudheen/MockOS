"""Live latency run (NFR-LAT-1/2/4) against real providers over a real SmallWebRTC connection.

Skeleton only. Intended procedure (VOICE_PIPELINE §7 region decision, TESTING §3):
1. Start the backend with DEEPGRAM_API_KEY, CARTESIA_API_KEY, OPENAI_API_KEY and TURN settings.
2. Create a session through the API, POST its SDP offer, and connect a headless WebRTC client
   that plays a recorded candidate utterance set (Indian English and Hinglish in the set).
3. Read the server-side TurnLatency records (interview latency_stats) and the client's
   candidate-stops-speaking -> first-audio timestamps. Report P50/P95 for both.

The test is skipped unless all three provider keys are set, and it never runs in the default suite.
"""

from __future__ import annotations

import os

import pytest

pytestmark = [pytest.mark.latency, pytest.mark.needs_keys]

REQUIRED_KEYS = ("DEEPGRAM_API_KEY", "CARTESIA_API_KEY", "OPENAI_API_KEY")


@pytest.mark.skipif(
    any(not os.environ.get(key) for key in REQUIRED_KEYS),
    reason="needs DEEPGRAM_API_KEY, CARTESIA_API_KEY and OPENAI_API_KEY",
)
def test_live_smallwebrtc_latency_run() -> None:
    pytest.skip("live harness is a skeleton; see module docstring for the procedure")
