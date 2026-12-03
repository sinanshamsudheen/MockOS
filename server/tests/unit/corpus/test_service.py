"""Corpus use cases against in-memory repositories, a fake embedder, fake agents and a fake
gift issuer. Covers FR-CORP-1..4, FR-ADM-1 and NFR-PRIV-1 at the application level."""

from __future__ import annotations

import uuid
from typing import Literal

import pytest
from tests.unit.corpus.fakes import (
    FakeAgents,
    FakeEmbedder,
    FakeGifts,
    MemCompanies,
    MemContributions,
    MemQuestions,
    MemSessionDerived,
    vector_for,
)

from mockos.modules.agents.application.public import ContributionAssessmentResult
from mockos.modules.corpus.application.errors import (
    ContributionNotReviewableError,
    UnknownCompanyError,
)
from mockos.modules.corpus.application.public import (
    QAPair,
    RetrievalQuery,
    SessionIngestRequest,
)
from mockos.modules.corpus.application.services import CorpusService
from mockos.modules.corpus.application.views import QuestionInput
from mockos.modules.corpus.domain.curated import CompanyData, CompanyProfileData, CuratedQuestion
from mockos.modules.corpus.domain.gate import GateThresholds
from mockos.modules.corpus.domain.models import QuestionDraft
from mockos.modules.corpus.domain.policy import CorpusPolicy
from mockos.shared.types import Branch, ContributionStatus, Difficulty, SourceKind, UserId, new_id

POLICY = CorpusPolicy(
    rag_min_company_questions=2,
    rag_dedupe_similarity=0.92,
    rag_exclude_asked_days=30,
    embedding_batch_size=2,
    hint_cache_size=8,
    contribution_gate=GateThresholds(accept_min=0.6, reject_below=0.4),
)


class Harness:
    def __init__(self, agents: FakeAgents | None = None, gifts: FakeGifts | None = None) -> None:
        self.companies = MemCompanies()
        self.questions = MemQuestions()
        self.contributions = MemContributions()
        self.session_derived = MemSessionDerived()
        self.embedder = FakeEmbedder()
        self.agents = agents or FakeAgents()
        self.gifts = gifts or FakeGifts()
        self.service = CorpusService(
            companies=self.companies,
            questions=self.questions,
            contributions=self.contributions,
            session_derived=self.session_derived,
            embedder=self.embedder,
            agents=self.agents,
            gifts=self.gifts,
            policy=POLICY,
        )

    async def seed_companies(self) -> None:
        await self.service.load_companies(
            [
                _company("tcs-nqt", ["mass_recruiter"]),
                _company("infosys-infytq", ["mass_recruiter"]),
                _company("amazon-india", ["faang"]),
            ]
        )


def _company(slug: str, tracks: list[str]) -> CompanyData:
    return CompanyData(slug=slug, name=slug.upper(), tracks=tracks, profile=CompanyProfileData())


def _assessment(
    completeness: float, specificity: float, questions: list[str] | None = None
) -> ContributionAssessmentResult:
    return ContributionAssessmentResult(
        completeness=completeness,
        specificity=specificity,
        company_slug=None,
        round_type=None,
        questions=questions or [],
        feedback="thanks" if completeness < 0.6 else None,
    )


USER = UserId(uuid.uuid4())
RAW = "Asked in TCS NQT: explain how you would reverse a linked list in place."


async def test_accepted_contribution_gets_gift_code() -> None:
    """FR-CORP-4: both scores >= accept_min -> accepted, questions ingested, gift code issued."""
    h = Harness(
        agents=FakeAgents(assessment=_assessment(0.9, 0.8, ["Reverse a linked list in place?"]))
    )
    await h.seed_companies()
    record = await h.service.submit_contribution(USER, "TCS NQT", "DSA round", RAW)
    assert record.status is ContributionStatus.ACCEPTED
    assert record.gift_code == "GIFT000001"
    assert h.gifts.issued == [(USER, record.id)]
    assert record.company_slug == "tcs-nqt"
    assert record.round_type == "dsa"
    ingested = [r for r, _ in h.questions.rows.values()]
    assert [q.source for q in ingested] == [SourceKind.CONTRIBUTION]


async def test_borderline_contribution_waits_in_review_queue_without_gift() -> None:
    """FR-CORP-4: a score between the thresholds -> needs_review, no gift code yet."""
    h = Harness(agents=FakeAgents(assessment=_assessment(0.5, 0.9)))
    await h.seed_companies()
    record = await h.service.submit_contribution(USER, "tcs-nqt", "hr", RAW)
    assert record.status is ContributionStatus.NEEDS_REVIEW
    assert record.gift_code is None
    assert h.gifts.issued == []


async def test_low_score_is_rejected_with_feedback() -> None:
    """FR-CORP-4: any score < reject_below -> rejected, feedback returned, no gift code."""
    h = Harness(agents=FakeAgents(assessment=_assessment(0.2, 0.9)))
    await h.seed_companies()
    record = await h.service.submit_contribution(USER, "tcs-nqt", "hr", RAW)
    assert record.status is ContributionStatus.REJECTED
    assert record.assessment is not None
    assert record.assessment.feedback == "thanks"
    assert record.gift_code is None
    assert h.questions.rows == {}


async def test_assessment_outage_keeps_submission_for_review() -> None:
    """Assessment failure must not lose the text: it goes to the review queue."""
    h = Harness(agents=FakeAgents(fail_assess=True))
    await h.seed_companies()
    record = await h.service.submit_contribution(USER, "tcs-nqt", "hr", RAW)
    assert record.status is ContributionStatus.NEEDS_REVIEW
    assert record.assessment is None
    assert record.raw_text


async def test_gift_issuer_outage_leaves_contribution_accepted_without_code() -> None:
    """FR-CORP-4: a gift failure must not undo an accepted contribution."""
    h = Harness(
        agents=FakeAgents(assessment=_assessment(0.9, 0.9, ["Explain a hash map briefly?"])),
        gifts=FakeGifts(fail=True),
    )
    await h.seed_companies()
    record = await h.service.submit_contribution(USER, "tcs-nqt", "dsa", RAW)
    assert record.status is ContributionStatus.ACCEPTED
    assert record.gift_code is None


async def test_contribution_text_is_scrubbed_before_storage() -> None:
    """NFR-PRIV-1: contributions are PII-scrubbed before assessment and storage."""
    agents = FakeAgents(
        scrub_map={"Priya": "[NAME]"},
        assessment=_assessment(0.5, 0.5),
    )
    h = Harness(agents=agents)
    await h.seed_companies()
    text = "Priya asked me at priya@example.com about graphs in the DSA round."
    record = await h.service.submit_contribution(USER, "tcs-nqt", "dsa", text)
    assert "Priya" not in record.raw_text
    assert "priya@example.com" not in record.raw_text
    assert agents.scrub_calls[0].startswith("Priya")  # scrubber receives the original text
    assert "[EMAIL]" in record.raw_text


async def test_admin_accept_ingests_questions_and_issues_gift() -> None:
    """FR-ADM-1: admin accept on a needs_review item ingests questions and issues a gift."""
    h = Harness(
        agents=FakeAgents(assessment=_assessment(0.5, 0.5, ["Explain a segment tree in brief?"]))
    )
    await h.seed_companies()
    pending = await h.service.submit_contribution(USER, "tcs-nqt", "dsa", RAW)
    assert pending.status is ContributionStatus.NEEDS_REVIEW
    reviewer = UserId(uuid.uuid4())
    accepted = await h.service.decide_contribution(reviewer, pending.id, "accept")
    assert accepted.status is ContributionStatus.ACCEPTED
    assert accepted.reviewed_by == reviewer
    assert accepted.reviewed_at is not None
    assert accepted.gift_code is not None
    assert len(h.questions.rows) == 1


async def test_admin_reject_and_repeat_decision_conflict() -> None:
    """FR-ADM-1: only items awaiting review can be decided (prevents double ingestion)."""
    h = Harness(agents=FakeAgents(assessment=_assessment(0.5, 0.5)))
    await h.seed_companies()
    pending = await h.service.submit_contribution(USER, "tcs-nqt", "dsa", RAW)
    rejected = await h.service.decide_contribution(USER, pending.id, "reject")
    assert rejected.status is ContributionStatus.REJECTED
    with pytest.raises(ContributionNotReviewableError):
        await h.service.decide_contribution(USER, pending.id, "accept")


async def test_contributions_listing_is_per_owner() -> None:
    """Ownership: a user only lists their own contributions."""
    h = Harness(agents=FakeAgents(assessment=_assessment(0.5, 0.5)))
    await h.seed_companies()
    other = UserId(uuid.uuid4())
    mine = await h.service.submit_contribution(USER, "tcs-nqt", "dsa", RAW)
    await h.service.submit_contribution(other, "tcs-nqt", "dsa", RAW)
    rows, cursor = await h.service.list_own_contributions(USER, None, 20)
    assert [r.id for r in rows] == [mine.id]
    assert cursor is None


async def test_session_ingestion_scrubs_and_stores_unlinkable_source_ref() -> None:
    """FR-CORP-2, NFR-PRIV-1: session Q/A is scrubbed; source_ref is a random v4 UUID."""
    agents = FakeAgents(scrub_map={"Rahul": "[NAME]"})
    h = Harness(agents=agents)
    await h.seed_companies()
    session_id = new_id()
    await h.service.ingest_session(
        SessionIngestRequest(
            company_slug="tcs-nqt",
            branch=Branch.CS,
            qa_pairs=[
                QAPair(
                    question="Rahul, how would you detect a cycle in a linked list?",
                    answer="Call me at rahul@example.com, I would use two pointers.",
                    quality=0.8,
                )
            ],
            verified=True,
        )
    )
    [draft] = h.session_derived.drafts
    assert draft.source_ref.version == 4
    assert draft.source_ref != session_id
    serialised = draft.model_dump_json()
    assert "Rahul" not in serialised
    assert "rahul@example.com" not in serialised
    assert draft.verified is True
    [(question, _)] = h.questions.rows.values()
    assert question.source is SourceKind.SESSION
    assert "Rahul" not in question.prompt
    assert question.verified is True


async def test_session_scrub_failure_stores_nothing() -> None:
    """NFR-PRIV-1: fail closed. If scrubbing fails, no session row and no question is written."""
    h = Harness(agents=FakeAgents(fail_scrub=True))
    await h.seed_companies()
    with pytest.raises(RuntimeError):
        await h.service.ingest_session(
            SessionIngestRequest(
                company_slug="tcs-nqt",
                branch=None,
                qa_pairs=[QAPair(question="Explain hashing in detail.", answer="a", quality=None)],
                verified=False,
            )
        )
    assert h.session_derived.drafts == []
    assert h.questions.rows == {}


async def test_session_verified_requires_known_company() -> None:
    """FR-CORP-3: verified is granted only with a placement flag and a known company."""
    h = Harness()
    await h.seed_companies()
    await h.service.ingest_session(
        SessionIngestRequest(
            company_slug=None,
            branch=None,
            qa_pairs=[QAPair(question="Explain hashing in detail.", answer="a", quality=None)],
            verified=True,
        )
    )
    assert h.session_derived.drafts[0].verified is False


async def test_curated_ingest_merges_near_duplicates() -> None:
    """RAG.md §3: a near-duplicate in the same company/round merges and bumps frequency."""
    h = Harness()
    await h.seed_companies()
    item = _curated("Explain the difference between a process and a thread.")
    first = await h.service.ingest_curated([item])
    second = await h.service.ingest_curated([item, item])
    assert (first.inserted, first.merged) == (1, 0)
    assert (second.inserted, second.merged) == (0, 2)
    [(record, _)] = h.questions.rows.values()
    assert record.frequency == 3


async def test_curated_unknown_company_is_rejected() -> None:
    h = Harness()
    await h.seed_companies()
    with pytest.raises(UnknownCompanyError):
        await h.service.ingest_curated([_curated("What is a mutex?", company="no-such-co")])


async def test_embeddings_are_batched_within_limit() -> None:
    """RAG.md §3: embed in batches of at most EMBEDDING_BATCH_SIZE."""
    h = Harness()
    await h.seed_companies()
    items = [_curated(f"Question number {i} about arrays?") for i in range(5)]
    await h.service.ingest_curated(items)
    assert h.embedder.batch_sizes
    assert max(h.embedder.batch_sizes) <= POLICY.embedding_batch_size


async def test_hint_embeddings_are_cached() -> None:
    """RAG.md §4: a repeated topic hint is embedded once per process (LRU)."""
    h = Harness()
    await h.seed_companies()
    await h.service.ingest_curated([_curated("What is a binary heap used for?")])
    query = RetrievalQuery(company_slug=None, branch=None, round_type="dsa", topic_hint="Heaps")
    await h.service.retrieve_questions(query)
    calls = h.embedder.calls
    await h.service.retrieve_questions(query)
    assert h.embedder.calls == calls


async def test_retrieval_widens_company_to_track() -> None:
    """RAG.md §4: company below RAG_MIN_COMPANY_QUESTIONS widens to its track siblings."""
    h = Harness()
    await h.seed_companies()
    await h.service.ingest_curated(
        [_curated("Company one dsa question about arrays?", company="tcs-nqt", round_type="dsa")]
    )
    await h.service.ingest_curated(
        [
            _curated(
                "Sibling company dsa question about trees?",
                company="infosys-infytq",
                round_type="dsa",
            )
        ]
    )
    await h.service.ingest_curated(
        [_curated("Generic dsa question about graphs and BFS?", round_type="dsa")]
    )
    query = RetrievalQuery(company_slug="tcs-nqt", branch=None, round_type="dsa", k=10)
    prompts = {c.prompt for c in await h.service.retrieve_questions(query)}
    assert prompts == {
        "Company one dsa question about arrays?",
        "Sibling company dsa question about trees?",
    }


async def test_retrieval_widens_to_generic_when_track_is_short() -> None:
    """RAG.md §4: with too few track questions as well, fall back to generic questions."""
    h = Harness()
    await h.seed_companies()
    await h.service.ingest_curated(
        [_curated("Generic dsa question about graphs and BFS?", round_type="dsa")]
    )
    query = RetrievalQuery(company_slug="amazon-india", branch=None, round_type="dsa", k=10)
    prompts = [c.prompt for c in await h.service.retrieve_questions(query)]
    assert prompts == ["Generic dsa question about graphs and BFS?"]


async def test_retrieval_excludes_questions_asked_to_user() -> None:
    """RAG.md §4 / FR-CORP-5: questions asked in the exclusion window are not repeated."""
    h = Harness()
    await h.seed_companies()
    await h.service.ingest_curated(
        [_curated("First generic dsa question about arrays?", round_type="dsa")]
    )
    await h.service.ingest_curated(
        [_curated("Second generic dsa question about hashing?", round_type="dsa")]
    )
    query = RetrievalQuery(user_id=USER, company_slug=None, branch=None, round_type="dsa", k=10)
    first = await h.service.retrieve_questions(query)
    await h.service.mark_questions_asked(USER, [first[0].id])
    again = await h.service.retrieve_questions(query)
    assert first[0].id not in {c.id for c in again}
    assert len(again) == len(first) - 1


async def test_retrieval_filters_by_difficulty_range() -> None:
    h = Harness()
    await h.seed_companies()
    await h.service.ingest_curated(
        [_curated("An easy generic dsa question about arrays?", round_type="dsa")]
    )
    await h.service.ingest_curated(
        [
            CuratedQuestion(
                round_type="dsa",
                topic="x",
                difficulty=Difficulty.HARD,
                prompt="A hard generic dsa question about flows?",
            )
        ]
    )
    query = RetrievalQuery(
        company_slug=None,
        branch=None,
        round_type="dsa",
        difficulty_min=Difficulty.HARD,
        difficulty_max=Difficulty.HARD,
        k=10,
    )
    results = await h.service.retrieve_questions(query)
    assert [c.difficulty for c in results] == [Difficulty.HARD]


async def test_admin_question_create_normalises_and_updates_embedding_on_prompt_change() -> None:
    """FR-ADM-1: question CRUD; re-embed only when the prompt changes."""
    h = Harness()
    await h.seed_companies()
    data = QuestionInput(
        company_slug="TCS NQT",
        round_type="System Design",
        topic="caching",
        difficulty=Difficulty.EASY,
        prompt="What is a cache stampede and how do you prevent it?",
    )
    created = await h.service.create_question(data)
    assert created.company_slug == "tcs-nqt"
    assert created.round_type == "system_design"
    calls = h.embedder.calls
    same = await h.service.update_question(created.id, data.model_copy(update={"topic": "x"}))
    assert h.embedder.calls == calls  # prompt unchanged: no re-embed
    assert same.topic == "x"
    await h.service.update_question(
        created.id, data.model_copy(update={"prompt": "Different prompt text here?"})
    )
    assert h.embedder.calls == calls + 1


def _curated(
    prompt: str,
    *,
    company: str | None = None,
    round_type: str = "core",
    difficulty: Literal["easy", "medium", "hard"] = "easy",
) -> CuratedQuestion:
    return CuratedQuestion(
        company=company,
        round_type=round_type,
        topic="t",
        difficulty=Difficulty(difficulty),
        prompt=prompt,
    )


async def test_generic_widening_keeps_company_own_questions() -> None:
    """RAG.md §4: widening is a superset. A company's own questions survive generic fallback."""
    h = Harness()
    await h.seed_companies()
    await h.service.ingest_curated(
        [_curated("Own dsa question about heaps?", company="amazon-india", round_type="dsa")]
    )
    await h.service.ingest_curated(
        [_curated("Generic dsa question about graphs?", round_type="dsa")]
    )
    query = RetrievalQuery(company_slug="amazon-india", branch=None, round_type="dsa", k=10)
    prompts = {c.prompt for c in await h.service.retrieve_questions(query)}
    assert prompts == {"Own dsa question about heaps?", "Generic dsa question about graphs?"}


async def test_admin_edit_keeps_original_source() -> None:
    """FR-ADM-1: editing a community-sourced question must not relabel it as curated."""
    h = Harness()
    await h.seed_companies()
    draft = QuestionDraft(
        company_slug=None,
        branch=None,
        round_type="dsa",
        topic="t",
        difficulty=Difficulty.EASY,
        prompt="A community question about stacks?",
        source=SourceKind.CONTRIBUTION,
    )
    record = await h.questions.add(draft, vector_for(draft.prompt))
    data = QuestionInput(
        round_type="dsa",
        topic="stacks",
        difficulty=Difficulty.MEDIUM,
        prompt="A community question about stacks, reworded?",
    )
    updated = await h.service.update_question(record.id, data)
    assert updated.source is SourceKind.CONTRIBUTION
    assert updated.topic == "stacks"


async def test_admin_accept_retries_missing_assessment() -> None:
    """FR-ADM-1: a contribution whose assessment failed is assessed again on accept."""
    agents = FakeAgents(fail_assess=True)
    h = Harness(agents=agents)
    await h.seed_companies()
    pending = await h.service.submit_contribution(USER, "tcs-nqt", "dsa", RAW)
    assert pending.status is ContributionStatus.NEEDS_REVIEW

    agents.fail_assess = False
    agents.assessment = _assessment(0.9, 0.9, ["Explain an LRU cache in brief?"])
    accepted = await h.service.decide_contribution(USER, pending.id, "accept")
    assert accepted.status is ContributionStatus.ACCEPTED
    assert accepted.assessment is not None
    assert accepted.gift_code is not None
    assert len(h.questions.rows) == 1


async def test_failed_reassessment_keeps_item_queued() -> None:
    """A reassessment failure on accept propagates; nothing is ingested or gifted."""
    h = Harness(agents=FakeAgents(fail_assess=True))
    await h.seed_companies()
    pending = await h.service.submit_contribution(USER, "tcs-nqt", "dsa", RAW)
    with pytest.raises(RuntimeError):
        await h.service.decide_contribution(USER, pending.id, "accept")
    stored = await h.contributions.get(pending.id)
    assert stored is not None
    assert stored.status is ContributionStatus.NEEDS_REVIEW
    assert h.gifts.issued == []


async def test_stranded_pending_row_can_be_decided() -> None:
    """A crash between create and save leaves a pending row; admins can still decide it."""
    h = Harness(agents=FakeAgents(assessment=_assessment(0.2, 0.2)))
    await h.seed_companies()
    stranded = await h.contributions.create(USER, "tcs-nqt", "dsa", RAW)
    rejected = await h.service.decide_contribution(USER, stranded.id, "reject")
    assert rejected.status is ContributionStatus.REJECTED


async def test_session_questions_keep_their_round_type() -> None:
    """FR-CORP-2/FR-CORP-5: session-derived questions are stored under the interview's round
    type (so retrieval by round finds them); unknown/missing round types fall back."""
    h = Harness(agents=FakeAgents(scrub_map={}))
    await h.seed_companies()
    await h.service.ingest_session(
        SessionIngestRequest(
            company_slug="tcs-nqt",
            branch=Branch.CS,
            qa_pairs=[
                QAPair(
                    question="How would you detect a cycle in a linked list?",
                    answer="Two pointers.",
                    round_type="dsa",
                ),
                QAPair(
                    question="Tell me about a time you disagreed with a teammate.",
                    answer="In my final-year project...",
                ),
            ],
            verified=False,
        )
    )
    rounds = sorted(q.round_type for q, _ in h.questions.rows.values())
    assert rounds == ["dsa", "general"]
