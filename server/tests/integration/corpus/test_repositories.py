"""Repository SQL on Postgres+pgvector: vector ordering, structured filters, NULL handling,
exposure exclusion, fallback widening, keyset pages, and ownership of contributions."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from tests.integration.corpus.conftest import SEED_COMPANIES, build_wiring

from mockos.modules.corpus.application.public import RetrievalQuery
from mockos.modules.corpus.domain.curated import CuratedQuestion
from mockos.modules.corpus.domain.models import (
    QuestionDraft,
    QuestionScope,
    RetrievalCriteria,
    SessionDerivedDraft,
)
from mockos.modules.corpus.persistence.companies import SqlCompanyRepository
from mockos.modules.corpus.persistence.contributions import (
    SqlContributionRepository,
    SqlSessionDerivedRepository,
)
from mockos.modules.corpus.persistence.questions import SqlQuestionRepository
from mockos.shared.db import SessionFactory
from mockos.shared.types import Branch, ContributionStatus, Difficulty, SourceKind, UserId, new_id

MakeUser = Callable[[], Awaitable[UserId]]


def _unit(i: int) -> list[float]:
    v = [0.0] * 1536
    v[i] = 1.0
    return v


def _draft(
    prompt: str,
    *,
    company: str | None = None,
    round_type: str = "dsa",
    difficulty: Difficulty = Difficulty.EASY,
    branch: Branch | None = None,
) -> QuestionDraft:
    return QuestionDraft(
        company_slug=company,
        branch=branch,
        round_type=round_type,
        topic="t",
        difficulty=difficulty,
        prompt=prompt,
        source=SourceKind.CURATED,
    )


async def _seed_companies(sessions: SessionFactory) -> None:
    await SqlCompanyRepository(sessions).upsert_many(SEED_COMPANIES)


async def test_vector_search_orders_by_cosine_distance(clean_db: SessionFactory) -> None:
    """RAG.md §4 / DATABASE.md §7: with a topic hint, results are ordered by ``embedding <=> q``."""
    await _seed_companies(clean_db)
    repo = SqlQuestionRepository(clean_db)
    far = await repo.add(_draft("far away question one"), _unit(10))
    near = await repo.add(_draft("near question two"), _unit(3))
    mid = await repo.add(_draft("middle question three"), _mix(3, 4))
    criteria = RetrievalCriteria(
        scope=None,
        branch=None,
        round_type="dsa",
        difficulties=(Difficulty.EASY,),
        hint_vector=tuple(_unit(3)),
        limit=5,
    )
    ids = [r.id for r in await repo.search(criteria)]
    assert ids == [near.id, mid.id, far.id]


def _mix(a: int, b: int) -> list[float]:
    v = [0.0] * 1536
    v[a] = 0.7071068
    v[b] = 0.7071068
    return v


async def test_structured_filters_apply_before_ranking(clean_db: SessionFactory) -> None:
    """DATABASE.md §7: company, round, difficulty and branch filters; NULL branch matches all."""
    await _seed_companies(clean_db)
    repo = SqlQuestionRepository(clean_db)
    await repo.add(_draft("tcs dsa easy", company="tcs-nqt"), _unit(1))
    await repo.add(_draft("tcs core easy", company="tcs-nqt", round_type="core"), _unit(2))
    await repo.add(_draft("tcs dsa hard", company="tcs-nqt", difficulty=Difficulty.HARD), _unit(3))
    await repo.add(_draft("generic dsa", company=None), _unit(4))
    await repo.add(_draft("cs only dsa", company=None, branch=Branch.CS), _unit(5))
    await repo.add(_draft("ece only dsa", company=None, branch=Branch.ECE), _unit(6))

    def crit(scope: QuestionScope | None, **kw: object) -> RetrievalCriteria:
        base: dict[str, object] = {
            "scope": scope,
            "branch": None,
            "round_type": "dsa",
            "difficulties": (Difficulty.EASY, Difficulty.MEDIUM),
            "limit": 20,
        }
        return RetrievalCriteria.model_validate(base | kw)

    own = await repo.search(crit(QuestionScope(company_slugs=("tcs-nqt",))))
    assert {q.prompt for q in own} == {"tcs dsa easy"}
    generic = await repo.search(crit(QuestionScope(include_generic=True)))
    assert {q.prompt for q in generic} == {"generic dsa", "cs only dsa", "ece only dsa"}
    cs = await repo.search(crit(None, branch=Branch.CS))
    assert "ece only dsa" not in {q.prompt for q in cs}
    assert "cs only dsa" in {q.prompt for q in cs}


async def test_exposure_exclusion_uses_window(
    clean_db: SessionFactory, make_user: MakeUser
) -> None:
    """RAG.md §4: questions asked within the window are excluded; older exposures are not."""
    await _seed_companies(clean_db)
    user = await make_user()
    repo = SqlQuestionRepository(clean_db)
    asked = await repo.add(_draft("asked already"), _unit(1))
    fresh = await repo.add(_draft("never asked"), _unit(2))
    await repo.mark_asked(UUID(str(user)), [asked.id])
    since = datetime.now(UTC) - timedelta(days=30)
    criteria = RetrievalCriteria(
        scope=None,
        branch=None,
        round_type="dsa",
        difficulties=(Difficulty.EASY,),
        not_asked_by=UUID(str(user)),
        asked_since=since,
        limit=10,
    )
    assert [q.id for q in await repo.search(criteria)] == [fresh.id]
    # Window in the future: the exposure is older than the cutoff, so it no longer excludes.
    later = criteria.model_copy(update={"asked_since": datetime.now(UTC) + timedelta(days=1)})
    assert {q.id for q in await repo.search(later)} == {asked.id, fresh.id}


async def test_mark_asked_upserts_without_violating_primary_key(
    clean_db: SessionFactory, make_user: MakeUser
) -> None:
    """Asking the same question twice refreshes asked_at instead of failing on the PK."""
    user = UUID(str(await make_user()))
    repo = SqlQuestionRepository(clean_db)
    q = await repo.add(_draft("repeat me"), _unit(1))
    await repo.mark_asked(user, [q.id])
    await repo.mark_asked(user, [q.id])


async def test_fallback_widening_uses_real_counts(clean_db: SessionFactory) -> None:
    """RAG.md §4 via SQL: company -> track siblings -> generic, from live counts."""
    await _seed_companies(clean_db)
    wiring = build_wiring(clean_db)
    await wiring.service.ingest_curated(
        [
            _curated("tcs dsa question about arrays", company="tcs-nqt"),
            _curated("infosys dsa question about trees", company="infosys-infytq"),
            _curated("generic dsa question about graphs"),
        ]
    )
    q = RetrievalQuery(company_slug="tcs-nqt", branch=None, round_type="dsa", k=10)
    got = {c.prompt for c in await wiring.service.retrieve_questions(q)}
    assert got == {"tcs dsa question about arrays", "infosys dsa question about trees"}
    q_amazon = RetrievalQuery(company_slug="amazon-india", branch=None, round_type="dsa", k=10)
    assert {c.prompt for c in await wiring.service.retrieve_questions(q_amazon)} == {
        "generic dsa question about graphs"
    }


async def test_nearest_matches_null_company_for_dedupe(clean_db: SessionFactory) -> None:
    """RAG.md §3: dedupe scope is the same company (NULL matches NULL) and round."""
    await _seed_companies(clean_db)
    repo = SqlQuestionRepository(clean_db)
    await repo.add(_draft("generic one"), _unit(7))
    hit = await repo.nearest(None, "dsa", _unit(7))
    assert hit is not None
    assert hit[1] > 0.99
    assert await repo.nearest("tcs-nqt", "dsa", _unit(7)) is None


async def test_companies_upsert_and_track_overlap(clean_db: SessionFactory) -> None:
    repo = SqlCompanyRepository(clean_db)
    await repo.upsert_many(SEED_COMPANIES)
    await repo.upsert_many([SEED_COMPANIES[0].model_copy(update={"name": "Renamed"})])
    renamed = await repo.get("tcs-nqt")
    assert renamed is not None
    assert renamed.name == "Renamed"
    assert await repo.slugs_sharing_tracks(["mass_recruiter"]) == ["infosys-infytq", "tcs-nqt"]


async def test_keyset_pages_do_not_repeat_or_skip(clean_db: SessionFactory) -> None:
    """API.md §1: keyset pagination on (created_at, id) returns each row exactly once."""
    await _seed_companies(clean_db)
    repo = SqlQuestionRepository(clean_db)
    for i in range(5):
        await repo.add(_draft(f"paged question {i}"), _unit(i))
    seen: list[UUID] = []
    cursor = None
    for _ in range(10):
        page = await repo.list_page(None, None, cursor, 3)
        seen += [q.id for q in page]
        if len(page) < 3:
            break
        cursor = (page[-1].created_at, page[-1].id)
    assert len(seen) == 5
    assert len(set(seen)) == 5


async def test_contributions_are_listed_per_owner(
    clean_db: SessionFactory, make_user: MakeUser
) -> None:
    """Ownership: each user lists only their own contributions (NFR-PRIV-1 / SECURITY.md §1)."""
    a = UserId(await make_user())
    b = UserId(await make_user())
    repo = SqlContributionRepository(clean_db)
    mine = await repo.create(a, "tcs-nqt", "dsa", "text a")
    await repo.create(b, "tcs-nqt", "dsa", "text b")
    listed = await repo.list_for_user(a, None, 10)
    assert [r.id for r in listed] == [mine.id]
    saved = await repo.save(mine.model_copy(update={"status": ContributionStatus.ACCEPTED}))
    assert saved.status is ContributionStatus.ACCEPTED


async def test_session_derived_row_stores_random_source_ref(clean_db: SessionFactory) -> None:
    """FR-CORP-2: session rows keep only the random source_ref, never a session id."""
    repo = SqlSessionDerivedRepository(clean_db)
    ref = new_id()
    await repo.add(
        SessionDerivedDraft(
            source_ref=ref, company_slug=None, branch=None, scrubbed_qa=(), verified=False
        )
    )
    async with clean_db() as s:
        from sqlalchemy import text

        row = (await s.execute(text("SELECT source_ref FROM corpus.session_derived"))).scalar_one()
    assert row == ref


def _curated(prompt: str, *, company: str | None = None) -> CuratedQuestion:
    return CuratedQuestion(
        company=company, round_type="dsa", topic="t", difficulty="easy", prompt=prompt
    )


async def test_generic_widening_keeps_company_question_in_sql(clean_db: SessionFactory) -> None:
    """RAG.md §4 via SQL: a company with one question still sees it next to generic ones."""
    await _seed_companies(clean_db)
    wiring = build_wiring(clean_db)
    await wiring.service.ingest_curated(
        [
            _curated("amazon dsa question about heaps", company="amazon-india"),
            _curated("generic dsa question about graphs"),
        ]
    )
    q = RetrievalQuery(company_slug="amazon-india", branch=None, round_type="dsa", k=10)
    got = {c.prompt for c in await wiring.service.retrieve_questions(q)}
    assert got == {"amazon dsa question about heaps", "generic dsa question about graphs"}
