"""CorpusService: implements ``CorpusFacade`` for other modules and the corpus API use cases.

Ingestion entry points take already-parsed items (see ``providers/yaml_seeds.py`` for file
loading) so the composition root or a CLI can drive them.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from typing import Literal
from uuid import UUID

from mockos.modules.corpus.application.errors import (
    ContributionNotFoundError,
    ContributionNotReviewableError,
    InvalidCursorError,
    QuestionNotFoundError,
    UnknownCompanyError,
)
from mockos.modules.corpus.application.ingestion import Ingestor
from mockos.modules.corpus.application.ports import (
    AgentsPort,
    CompanyRepository,
    ContributionRepository,
    Embedder,
    GiftCodeIssuer,
    QuestionRepository,
    SessionDerivedRepository,
)
from mockos.modules.corpus.application.public import (
    Company,
    CompanyProfile,
    QAPair,
    QuestionCandidate,
    RetrievalQuery,
    SessionIngestRequest,
)
from mockos.modules.corpus.application.retrieval import Retriever
from mockos.modules.corpus.application.views import QuestionInput
from mockos.modules.corpus.domain import normalise
from mockos.modules.corpus.domain.curated import CompanyData, CuratedQuestion
from mockos.modules.corpus.domain.cursor import decode_cursor, encode_cursor
from mockos.modules.corpus.domain.gate import GateThresholds, decide
from mockos.modules.corpus.domain.models import (
    AssessmentData,
    ContributionRecord,
    IngestStats,
    QuestionDraft,
    QuestionRecord,
    ScrubbedQA,
    SessionDerivedDraft,
)
from mockos.modules.corpus.domain.pii import regex_scrub
from mockos.modules.corpus.domain.policy import CorpusPolicy, verified_flag
from mockos.shared.clock import utc_now
from mockos.shared.errors import InvalidRequestError
from mockos.shared.types import ContributionStatus, Difficulty, SourceKind, UserId

logger = logging.getLogger(__name__)

# TODO(decision): QAPair carries no round/topic/difficulty, so session-derived questions use
# these defaults and are not returned for specific round types until the interview module can
# pass them (needs a frozen-DTO change).
SESSION_ROUND_TYPE = "general"
SESSION_TOPIC = "session"
SESSION_DIFFICULTY = Difficulty.MEDIUM
COMMUNITY_TOPIC = "community"
COMMUNITY_DIFFICULTY = Difficulty.MEDIUM
GENERIC_ROUND_TYPE = "general"
MIN_PROMPT_CHARS = 10

type Cursor = tuple[datetime, UUID]


class CorpusService:
    def __init__(
        self,
        *,
        companies: CompanyRepository,
        questions: QuestionRepository,
        contributions: ContributionRepository,
        session_derived: SessionDerivedRepository,
        embedder: Embedder,
        agents: AgentsPort,
        gifts: GiftCodeIssuer,
        policy: CorpusPolicy,
    ) -> None:
        self._companies = companies
        self._questions = questions
        self._contributions = contributions
        self._session_derived = session_derived
        self._agents = agents
        self._gifts = gifts
        self._gate: GateThresholds = policy.contribution_gate
        self._ingestor = Ingestor(
            questions=questions, embedder=embedder, agents=agents, policy=policy
        )
        self._retriever = Retriever(
            companies=companies, questions=questions, embedder=embedder, policy=policy
        )

    # --- CorpusFacade (used by the interview module) ------------------------------------

    async def list_companies(self) -> list[Company]:
        return [_public_company(c) for c in await self._companies.list_all()]

    async def get_company(self, slug: str) -> Company | None:
        company = await self._companies.get(slug)
        return None if company is None else _public_company(company)

    async def retrieve_questions(self, query: RetrievalQuery) -> list[QuestionCandidate]:
        return await self._retriever.retrieve(query)

    async def mark_questions_asked(self, user_id: UserId, question_ids: list[UUID]) -> None:
        await self._questions.mark_asked(user_id, question_ids)

    async def ingest_session(self, request: SessionIngestRequest) -> None:
        if not request.qa_pairs:
            return
        company = await self._known_company_or_none(request.company_slug)
        verified = verified_flag(request.verified, company)
        # Scrub everything before any write: a failure stores nothing (fail closed).
        scrubbed = tuple([await self._scrub_pair(qa) for qa in request.qa_pairs])
        await self._session_derived.add(
            SessionDerivedDraft(
                # Random v4 UUID: not derivable from the session id or its creation time.
                source_ref=uuid.uuid4(),
                company_slug=company,
                branch=request.branch,
                scrubbed_qa=scrubbed,
                verified=verified,
            )
        )
        drafts = [
            QuestionDraft(
                company_slug=company,
                branch=request.branch,
                round_type=_session_round_type(qa.round_type),
                topic=SESSION_TOPIC,
                difficulty=SESSION_DIFFICULTY,
                prompt=qa.question,
                source=SourceKind.SESSION,
                verified=verified,
            )
            for qa in scrubbed
            if len(qa.question.strip()) >= MIN_PROMPT_CHARS
        ]
        await self._ingestor.add_questions(drafts)

    # --- ingestion ----------------------------------------------------------------------

    async def load_companies(self, items: Sequence[CompanyData]) -> int:
        await self._companies.upsert_many(list(items))
        return len(items)

    async def ingest_curated(self, items: Sequence[CuratedQuestion]) -> IngestStats:
        drafts = [
            QuestionDraft(
                company_slug=item.company,
                branch=item.branch,
                round_type=item.round_type,
                topic=item.topic,
                difficulty=item.difficulty,
                prompt=item.prompt,
                reference_notes=item.reference_notes,
                source=SourceKind.CURATED,
                verified=item.verified,
                year=item.year,
            )
            for item in items
        ]
        await self._require_known_companies(d.company_slug for d in drafts)
        return await self._ingestor.add_questions(drafts)

    async def ingest_contribution(self, record: ContributionRecord) -> IngestStats:
        """Turn the questions extracted from an accepted contribution into bank entries."""
        if record.assessment is None:
            return IngestStats()
        company = await self._known_company_or_none(record.company_slug)
        drafts: list[QuestionDraft] = []
        for text in record.assessment.questions:
            cleaned = regex_scrub(text.strip()).text
            if len(cleaned) < MIN_PROMPT_CHARS:
                continue
            drafts.append(
                QuestionDraft(
                    company_slug=company,
                    branch=None,
                    round_type=record.round_type or GENERIC_ROUND_TYPE,
                    topic=COMMUNITY_TOPIC,
                    difficulty=COMMUNITY_DIFFICULTY,
                    prompt=cleaned,
                    source=SourceKind.CONTRIBUTION,
                )
            )
        return await self._ingestor.add_questions(drafts)

    # --- contributions (API) --------------------------------------------------------------

    async def submit_contribution(
        self, user_id: UserId, company_slug: str, round_type: str, raw_text: str
    ) -> ContributionRecord:
        company = _normalised(normalise.company_slug, company_slug)
        round_ = _normalised(normalise.round_type, round_type)
        scrubbed = await self._ingestor.scrub(raw_text)
        record = await self._contributions.create(user_id, company, round_, scrubbed)

        assessment: AssessmentData | None
        try:
            assessment = await self._assess(record)
            status = decide(assessment.completeness, assessment.specificity, self._gate)
        except Exception:
            # Assessment outage: keep the text for a human rather than losing the submission.
            logger.exception("contribution %s assessment failed", record.id)
            assessment, status = None, ContributionStatus.NEEDS_REVIEW

        record = await self._contributions.save(
            record.model_copy(update={"assessment": assessment, "status": status})
        )
        if status is ContributionStatus.ACCEPTED:
            try:
                await self.ingest_contribution(record)
            except Exception:
                # Ingestion outage: send to the review queue so an admin can retry the accept.
                logger.exception("contribution %s ingestion failed", record.id)
                record = await self._contributions.save(
                    record.model_copy(update={"status": ContributionStatus.NEEDS_REVIEW})
                )
            else:
                record = await self._issue_gift_code(record)
        return record

    async def list_own_contributions(
        self, user_id: UserId, cursor: str | None, limit: int
    ) -> tuple[list[ContributionRecord], str | None]:
        rows = await self._contributions.list_for_user(user_id, _decode(cursor), limit + 1)
        return _paginate(rows, limit, lambda r: (r.created_at, r.id))

    async def list_review_queue(
        self, status: ContributionStatus, cursor: str | None, limit: int
    ) -> tuple[list[ContributionRecord], str | None]:
        rows = await self._contributions.list_by_status(status, _decode(cursor), limit + 1)
        return _paginate(rows, limit, lambda r: (r.created_at, r.id))

    async def decide_contribution(
        self,
        reviewer_id: UserId,
        contribution_id: UUID,
        decision: Literal["accept", "reject"],
    ) -> ContributionRecord:
        record = await self._contributions.get(contribution_id)
        if record is None:
            raise ContributionNotFoundError()
        # Pending rows are stranded by a crash between create and save; admins may decide them.
        if record.status not in (ContributionStatus.PENDING, ContributionStatus.NEEDS_REVIEW):
            raise ContributionNotReviewableError()
        reviewed = {"reviewed_by": reviewer_id, "reviewed_at": utc_now()}
        if decision == "reject":
            return await self._contributions.save(
                record.model_copy(update={"status": ContributionStatus.REJECTED, **reviewed})
            )
        if record.assessment is None:
            # Assessment failed at submit time: retry it now. A failure propagates and the
            # item stays in the queue.
            record = record.model_copy(update={"assessment": await self._assess(record)})
        # Ingest before saving the status: a failure leaves the item in the queue to retry.
        await self.ingest_contribution(record)
        accepted = await self._contributions.save(
            record.model_copy(update={"status": ContributionStatus.ACCEPTED, **reviewed})
        )
        return await self._issue_gift_code(accepted)

    async def _assess(self, record: ContributionRecord) -> AssessmentData:
        result = await self._agents.assess_contribution(
            record.raw_text, record.company_slug, record.round_type
        )
        return AssessmentData(
            completeness=result.completeness,
            specificity=result.specificity,
            company_slug=result.company_slug,
            round_type=result.round_type,
            questions=tuple(result.questions),
            feedback=result.feedback,
        )

    async def _issue_gift_code(self, record: ContributionRecord) -> ContributionRecord:
        """One gift code per accepted contribution with a user. A failure is logged and the
        contribution stays accepted without a code."""
        if record.gift_code is not None or record.user_id is None:
            return record
        try:
            code = await self._gifts.issue(UserId(record.user_id), record.id)
        except Exception:
            logger.exception("gift code issue failed for contribution %s", record.id)
            return record
        return await self._contributions.save(record.model_copy(update={"gift_code": code}))

    # --- admin question bank ----------------------------------------------------------------

    async def list_questions(
        self, company_slug: str | None, round_type: str | None, cursor: str | None, limit: int
    ) -> tuple[list[QuestionRecord], str | None]:
        rows = await self._questions.list_page(company_slug, round_type, _decode(cursor), limit + 1)
        return _paginate(rows, limit, lambda r: (r.created_at, r.id))

    async def get_question(self, question_id: UUID) -> QuestionRecord:
        record = await self._questions.get(question_id)
        if record is None:
            raise QuestionNotFoundError()
        return record

    async def create_question(self, data: QuestionInput) -> QuestionRecord:
        draft = await self._admin_draft(data)
        vector = (await self._ingestor.embed([draft.prompt]))[0]
        return await self._questions.add(draft, vector)

    async def update_question(self, question_id: UUID, data: QuestionInput) -> QuestionRecord:
        current = await self.get_question(question_id)
        # An edit changes content, not provenance: keep the original source.
        draft = (await self._admin_draft(data)).model_copy(update={"source": current.source})
        vector = None  # keep the stored embedding unless the prompt changed
        if draft.prompt != current.prompt:
            vector = (await self._ingestor.embed([draft.prompt]))[0]
        updated = await self._questions.update(question_id, draft, vector)
        if updated is None:
            raise QuestionNotFoundError()
        return updated

    async def delete_question(self, question_id: UUID) -> None:
        if not await self._questions.delete(question_id):
            raise QuestionNotFoundError()

    # --- helpers ------------------------------------------------------------------------------

    async def _scrub_pair(self, qa: QAPair) -> ScrubbedQA:
        return ScrubbedQA(
            question=await self._ingestor.scrub(qa.question),
            answer=await self._ingestor.scrub(qa.answer),
            quality=qa.quality,
            round_type=qa.round_type,
        )

    async def _known_company_or_none(self, slug: str | None) -> str | None:
        if slug is None:
            return None
        return slug if slug in await self._companies.existing_slugs([slug]) else None

    async def _require_known_companies(self, slugs: Iterable[str | None]) -> None:
        wanted = {s for s in slugs if s is not None}
        missing = wanted - await self._companies.existing_slugs(wanted)
        if missing:
            raise UnknownCompanyError(f"unknown company slugs: {sorted(missing)}")

    async def _admin_draft(self, data: QuestionInput) -> QuestionDraft:
        company = None
        if data.company_slug is not None:
            company = _normalised(normalise.company_slug, data.company_slug)
            await self._require_known_companies([company])
        return QuestionDraft(
            company_slug=company,
            branch=data.branch,
            round_type=_normalised(normalise.round_type, data.round_type),
            topic=data.topic,
            difficulty=data.difficulty,
            prompt=data.prompt,
            reference_notes=data.reference_notes,
            source=SourceKind.CURATED,
            verified=data.verified,
            year=data.year,
        )


def _public_company(company: CompanyData) -> Company:
    return Company(
        slug=company.slug,
        name=company.name,
        tracks=list(company.tracks),
        profile=CompanyProfile.model_validate(company.profile.model_dump()),
    )


def _session_round_type(raw: str | None) -> str:
    """Round type for a session-derived question; falls back to the generic bucket."""
    if not raw:
        return SESSION_ROUND_TYPE
    try:
        return normalise.round_type(raw)
    except ValueError:
        return SESSION_ROUND_TYPE


def _normalised(fn: Callable[[str], str], raw: str) -> str:
    try:
        return fn(raw)
    except ValueError as exc:
        raise InvalidRequestError(str(exc)) from exc


def _decode(cursor: str | None) -> Cursor | None:
    if cursor is None:
        return None
    try:
        return decode_cursor(cursor)
    except ValueError as exc:
        raise InvalidCursorError() from exc


def _paginate[T](
    rows: list[T], limit: int, key: Callable[[T], Cursor]
) -> tuple[list[T], str | None]:
    """``rows`` holds ``limit + 1`` items when another page exists."""
    if len(rows) <= limit:
        return rows, None
    page = rows[:limit]
    created_at, item_id = key(page[-1])
    return page, encode_cursor(created_at, item_id)
