"""Report hand-off on end (FR-XRAY-5 path) and consented corpus ingestion (NFR-PRIV-1)."""

from mockos.modules.corpus.application.public import Company, CompanyProfile
from mockos.modules.evaluation.application.public import Word
from mockos.modules.interview.application.public import TranscriptAppend, WordTiming
from mockos.shared.events import ReportReady
from mockos.shared.types import EndReason, InterviewMode, JobStatus, SessionId, Speaker

from .conftest import Harness, make_ctx


async def _run_session(h: Harness, *, corpus_consent: bool, placed: str | None = None) -> SessionId:
    h.identity.ctx = make_ctx(corpus_consent=corpus_consent, placed_company=placed)
    owner, sid = await h.new_candidate_session(company_slug=None)
    await h.service.attach_pipeline(sid, owner)
    await h.settle()
    h.service.append_transcript(
        sid,
        TranscriptAppend(
            speaker=Speaker.TECHNICAL, text="Explain a trie.", start_ms=0, end_ms=2000
        ),
    )
    h.service.append_transcript(
        sid,
        TranscriptAppend(
            speaker=Speaker.CANDIDATE,
            text="A trie stores prefixes.",
            start_ms=2000,
            end_ms=5000,
            words=[WordTiming(word="A", start_ms=2000, end_ms=2100, confidence=0.9)],
        ),
    )
    await h.settle()
    await h.service.end_session(sid, EndReason.USER)
    await h.settle()
    return sid


async def test_end_starts_report_with_decoded_words_and_flags(harness: Harness) -> None:
    """FR-XRAY-5: end_session hands the full transcript (decoded words) to evaluation."""
    sid = await _run_session(harness, corpus_consent=False)
    assert len(harness.evaluation.reports) == 1
    report = harness.evaluation.reports[0]
    assert report.session_id == sid
    assert [t.speaker for t in report.transcript] == [Speaker.TECHNICAL, Speaker.CANDIDATE]
    candidate = report.transcript[1]
    assert candidate.words
    assert isinstance(candidate.words[0], Word)
    assert candidate.words[0].word == "A"
    assert report.history_incomplete is False


async def test_consented_session_is_ingested_with_qa_pairs_when_report_ready(
    harness: Harness,
) -> None:
    """NFR-PRIV-1: ingest only consenting sessions; agent question maps to candidate answer."""
    sid = await _run_session(harness, corpus_consent=True, placed=None)
    await harness.service.handle_report_ready(
        ReportReady(session_id=SessionId(sid), status=JobStatus.READY)
    )
    assert len(harness.corpus.ingested) == 1
    request = harness.corpus.ingested[0]
    assert request.qa_pairs[0].question == "Explain a trie."
    assert request.qa_pairs[0].answer == "A trie stores prefixes."
    assert request.verified is False


async def test_verified_only_when_placed_company_matches_session_company(harness: Harness) -> None:
    """FR-CORP-3: verified only when the placed company matches the session company."""
    harness.corpus.companies = {
        "acme": Company(slug="acme", name="Acme", tracks=[], profile=CompanyProfile())
    }
    for placed, expected in (("Acme", True), ("Globex", False)):
        harness.identity.ctx = make_ctx(corpus_consent=True, placed_company=placed)
        owner, sid = await harness.new_candidate_session(
            company_slug="acme", mode=InterviewMode.COMPANY
        )
        await harness.service.attach_pipeline(sid, owner)
        await harness.settle()
        harness.service.append_transcript(
            sid, TranscriptAppend(speaker=Speaker.TECHNICAL, text="Q?", start_ms=0, end_ms=1000)
        )
        harness.service.append_transcript(
            sid, TranscriptAppend(speaker=Speaker.CANDIDATE, text="A.", start_ms=1000, end_ms=2000)
        )
        await harness.settle()
        await harness.service.end_session(sid, EndReason.USER)
        await harness.settle()
        await harness.service.handle_report_ready(
            ReportReady(session_id=SessionId(sid), status=JobStatus.READY)
        )
        assert harness.corpus.ingested[-1].verified is expected


async def test_not_consented_session_never_reaches_corpus(harness: Harness) -> None:
    """NFR-PRIV-1: a session without consent is never ingested."""
    sid = await _run_session(harness, corpus_consent=False)
    await harness.service.handle_report_ready(
        ReportReady(session_id=SessionId(sid), status=JobStatus.READY)
    )
    assert harness.corpus.ingested == []


async def test_failed_report_is_not_ingested(harness: Harness) -> None:
    sid = await _run_session(harness, corpus_consent=True)
    await harness.service.handle_report_ready(
        ReportReady(session_id=SessionId(sid), status=JobStatus.FAILED)
    )
    assert harness.corpus.ingested == []


async def test_consent_withdrawn_before_report_blocks_ingestion(harness: Harness) -> None:
    """FR-ACC-3: consent is revocable; a withdrawal before the report stops corpus ingestion."""
    sid = await _run_session(harness, corpus_consent=True)
    harness.identity.ctx = make_ctx(corpus_consent=False)
    await harness.service.handle_report_ready(
        ReportReady(session_id=SessionId(sid), status=JobStatus.READY)
    )
    assert harness.corpus.ingested == []
