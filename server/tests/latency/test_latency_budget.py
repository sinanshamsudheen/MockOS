"""Latency budget gates on the simulated pipeline (TESTING.md §3, VOICE_PIPELINE §7).

NFR-LAT-1: P50 EndOfTurn -> first TTS audio < 800 ms.
NFR-LAT-2: P95 EndOfTurn -> first TTS audio < 1500 ms.
NFR-LAT-4: the agent.state (pose/speaking) is sent at route commit, before the first audio frame
           (the client-side pose transition itself is < 100 ms; this asserts the server ordering).
Speculation (VOICE_PIPELINE §3): committed-speculation turns have P50 < 400 ms; pipeline overhead
(measured minus injected provider delay) P50 < 50 ms; the hit rate matches the scenario mix.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from tests.latency.harness import TurnResult, analyse, render_markdown, run_scenarios

pytestmark = pytest.mark.latency

REPORT_PATH = Path(__file__).with_name("latency_report.md")


@pytest.fixture(scope="module")
def results() -> list[TurnResult]:
    """Runs the 30 seeded turns once for the module and writes latency_report.md."""
    turns = asyncio.run(run_scenarios())
    REPORT_PATH.write_text(render_markdown(analyse(turns), turns))
    return turns


def test_thirty_turns_each_produce_one_measured_latency(results: list[TurnResult]) -> None:
    assert len(results) == 30
    assert all(r.latency.eot_to_audio_ms is not None for r in results)


def test_p50_and_p95_meet_nfr_lat_1_and_2(results: list[TurnResult]) -> None:
    """NFR-LAT-1: P50 < 800 ms. NFR-LAT-2: P95 < 1500 ms."""
    report = analyse(results)
    assert report.p50_ms is not None
    assert report.p50_ms < 800, report
    assert report.p95_ms is not None
    assert report.p95_ms < 1500, report


def test_committed_speculation_p50_under_400_ms(results: list[TurnResult]) -> None:
    """NFR-LAT-1 (speculation target, VOICE_PIPELINE §7): committed turns P50 < 400 ms."""
    report = analyse(results)
    assert report.committed_p50_ms is not None
    assert report.committed_p50_ms < 400, report


def test_pipeline_overhead_p50_under_50_ms(results: list[TurnResult]) -> None:
    """Measured minus the injected provider delay on the critical path: P50 < 50 ms."""
    report = analyse(results)
    assert report.overhead_p50_ms is not None
    assert report.overhead_p50_ms < 50, report


def test_speculation_hit_rate_matches_the_scenario_mix(results: list[TurnResult]) -> None:
    """Turns that speculated are the committed, missed and resumed ones; only committed hit."""
    mix = analyse(results).mix
    speculated = mix["committed"] + mix["miss"] + mix["resume"]
    report = analyse(results)
    assert report.speculated_turns == speculated
    assert report.committed_hits == mix["committed"]
    assert report.hit_rate == pytest.approx(mix["committed"] / speculated)


def test_agent_state_is_sent_at_commit_before_first_audio(results: list[TurnResult]) -> None:
    """NFR-LAT-4: agent.state (speaking, pose) is emitted at route commit, before first audio."""
    for result in results:
        assert result.agent_state_ts_ms, result.script.kind
        assert result.latency.audio_out_ms is not None, result.script.kind
        assert max(result.agent_state_ts_ms) <= result.latency.audio_out_ms, result.script.kind
