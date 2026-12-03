"""Pure voice domain: commit rule (FR-VOICE-1), TURN credentials and ICE list
(FR-VOICE-1, SECURITY §6),
latency percentiles (NFR-LAT-1/2, NFR-LAT-4 instrumentation), silence stages (FR-VOICE-6)."""

from __future__ import annotations

import base64
import hashlib
import hmac

from mockos.modules.voice.domain.commit_rule import can_commit_speculation, normalize_transcript
from mockos.modules.voice.domain.latency import TurnLatency, percentile, summarize
from mockos.modules.voice.domain.silence import silence_stage
from mockos.modules.voice.domain.turn import build_ice_servers, turn_rest_credentials

FILLERS = frozenset({"um", "uh", "yeah", "so", "erm"})


# --- commit rule (FR-VOICE-1, VOICE_PIPELINE.md §3) ----------------------------------


def _commit(eager: str, final: str, max_append: int = 3) -> bool:
    return can_commit_speculation(eager, final, fillers=FILLERS, max_filler_append=max_append)


def test_normalize_lowercases_and_strips_punctuation() -> None:
    assert normalize_transcript("Hello, World!  It's  fine.") == ("hello", "world", "its", "fine")


def test_identical_after_normalization_commits() -> None:
    """FR-VOICE-1: eager transcript equal to the final one (modulo case/punctuation) commits."""
    assert _commit("I used a hashmap.", "i used a hashmap")


def test_appending_up_to_max_filler_words_commits() -> None:
    assert _commit("I used a hashmap", "I used a hashmap um yeah so")  # 3 fillers


def test_appending_more_than_max_fillers_restarts() -> None:
    assert not _commit("I used a hashmap", "I used a hashmap um yeah so uh")  # 4 fillers


def test_appending_a_content_word_restarts() -> None:
    assert not _commit("I used a hashmap", "I used a hashmap and a trie")


def test_revised_words_restart() -> None:
    assert not _commit("I used a hashmap", "I used a treemap")


def test_final_shorter_than_eager_restarts() -> None:
    assert not _commit("I used a hashmap", "I used")


def test_max_filler_append_is_configurable() -> None:
    assert _commit("ok", "ok um", max_append=1)
    assert not _commit("ok", "ok um uh", max_append=1)


def test_filler_check_is_on_whole_words_not_substrings() -> None:
    assert not _commit("I think", "I thinkso")


# --- TURN REST credentials (SECURITY §1/§6, VOICE_PIPELINE §8) ------------------------


def test_turn_username_is_expiry_and_session() -> None:
    cred = turn_rest_credentials(secret="s3cret", session_id="abc", expires_at_unix=1_700_000_000)
    assert cred.username == "1700000000:abc"


def test_turn_credential_is_base64_hmac_sha1_of_username() -> None:
    """TURN REST scheme: credential = base64(HMAC-SHA1(secret, username))."""
    cred = turn_rest_credentials(secret="s3cret", session_id="abc", expires_at_unix=1_700_000_000)
    expected = base64.b64encode(
        hmac.new(b"s3cret", b"1700000000:abc", hashlib.sha1).digest()
    ).decode()
    assert cred.credential == expected


def test_turn_credentials_change_with_secret_and_session() -> None:
    a = turn_rest_credentials(secret="one", session_id="abc", expires_at_unix=1)
    b = turn_rest_credentials(secret="two", session_id="abc", expires_at_unix=1)
    c = turn_rest_credentials(secret="one", session_id="xyz", expires_at_unix=1)
    assert len({a.credential, b.credential, c.credential}) == 3


# --- ICE server list (VOICE_PIPELINE §8) ----------------------------------------------


def test_ice_list_has_stun_udp_turn_and_tcp_turns_with_expiring_creds() -> None:
    servers = build_ice_servers(
        host="turn.example.test",
        turn_port=3478,
        turns_port=5349,
        secret="s3cret",
        session_id="abc",
        now_unix=1_700_000_000,
        ttl_s=7200,
    )
    assert [s.urls for s in servers] == [
        ("stun:turn.example.test:3478",),
        ("turn:turn.example.test:3478?transport=udp",),
        ("turns:turn.example.test:5349?transport=tcp",),
    ]
    assert servers[0].username is None
    assert servers[0].credential is None
    for s in servers[1:]:
        assert s.username == "1700007200:abc"
        assert s.credential is not None


def test_ice_ttl_is_applied_to_expiry() -> None:
    servers = build_ice_servers(
        host="h", turn_port=1, turns_port=2, secret="x", session_id="s", now_unix=100, ttl_s=60
    )
    assert servers[1].username == "160:s"


# --- latency math (NFR-LAT-1/2, ARCHITECTURE §7) --------------------------------------


def test_percentile_nearest_rank() -> None:
    values = [10.0, 20.0, 30.0, 40.0, 50.0]
    assert percentile(values, 50) == 30.0
    assert percentile(values, 95) == 50.0
    assert percentile(values, 0) == 10.0


def test_percentile_of_empty_is_none() -> None:
    assert percentile([], 50) is None


def test_turn_latency_eot_to_audio() -> None:
    t = TurnLatency(turn_id=1, eot_ms=1000, audio_out_ms=1650, speculation_hit=True)
    assert t.eot_to_audio_ms == 650


def test_turn_latency_missing_timestamp_yields_none() -> None:
    assert TurnLatency(turn_id=1, eot_ms=None, audio_out_ms=500).eot_to_audio_ms is None


def test_summarize_session_aggregate() -> None:
    """NFR-LAT-2: P95 of EndOfTurn -> first audio out."""
    """NFR-LAT-1/2: P50/P95 of EndOfTurn -> first audio out; speculation hit rate."""
    turns = [
        TurnLatency(turn_id=i, eot_ms=0, audio_out_ms=ms, speculation_hit=i % 2 == 0)
        for i, ms in enumerate([100, 200, 300, 400])
    ]
    stats = summarize(turns)
    assert stats.count == 4
    assert stats.p50_ms == 200
    assert stats.p95_ms == 400
    assert stats.speculation_hit_rate == 0.5


def test_summarize_ignores_turns_without_audio() -> None:
    stats = summarize([TurnLatency(turn_id=1, eot_ms=0, audio_out_ms=None)])
    assert stats.count == 0
    assert stats.p50_ms is None
    assert stats.speculation_hit_rate is None


# --- silence stages (FR-VOICE-6, VOICE_PIPELINE §9) -----------------------------------


def test_silence_below_nudge_has_no_stage() -> None:
    assert silence_stage(7_999, nudge_ms=8000, skip_ms=30000) is None


def test_silence_at_nudge_is_nudge() -> None:
    assert silence_stage(8000, nudge_ms=8000, skip_ms=30000) == "nudge"


def test_silence_at_skip_is_skip() -> None:
    assert silence_stage(30000, nudge_ms=8000, skip_ms=30000) == "skip"
