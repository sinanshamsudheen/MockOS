"""RAG.md §3: dedupe threshold (cosine > RAG_DEDUPE_SIMILARITY) and the regex PII pass."""

import pytest

from mockos.modules.corpus.domain.dedupe import is_duplicate, similarity_from_distance
from mockos.modules.corpus.domain.pii import regex_scrub


def test_similarity_is_one_minus_cosine_distance() -> None:
    assert similarity_from_distance(0.1) == pytest.approx(0.9)


@pytest.mark.parametrize(
    ("similarity", "expected"),
    [(0.93, True), (0.92, False), (0.5, False), (1.0, True)],
)
def test_duplicate_is_strictly_above_threshold(similarity: float, expected: bool) -> None:
    assert is_duplicate(similarity, threshold=0.92) is expected


def test_regex_scrub_removes_email_phone_and_url() -> None:
    raw = "Mail me at jane.doe@example.com or call +91 98765 43210, notes at https://x.io/a"
    out = regex_scrub(raw)
    assert "jane.doe" not in out.text
    assert "98765" not in out.text
    assert "x.io" not in out.text
    assert set(out.removed) == {"email", "phone", "url"}


def test_regex_scrub_handles_indian_mobile_without_country_code() -> None:
    assert "9876543210" not in regex_scrub("reach 9876543210 anytime").text


def test_regex_scrub_handles_international_phone() -> None:
    assert "555-123-4567" not in regex_scrub("call +1-555-123-4567 now").text


def test_regex_scrub_keeps_numbers_and_code() -> None:
    raw = "Given n up to 2024 and array of 1000000000 values, return a[i] + 42"
    out = regex_scrub(raw)
    assert out.text == raw
    assert out.removed == ()


def test_regex_scrub_reports_nothing_for_clean_text() -> None:
    out = regex_scrub("Explain a hash map.")
    assert out.text == "Explain a hash map."
    assert out.removed == ()
