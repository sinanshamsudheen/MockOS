"""FR-CODE-1..5, NFR-LAT-5: code_exec HTTP routes with the real service and repositories."""

from collections.abc import Callable
from uuid import UUID

from mockos.modules.code_exec.api import router as code_exec_router
from mockos.modules.code_exec.application.seed_loader import load_problems
from mockos.modules.code_exec.application.services import CodeExecService, ExecutionPolicy
from mockos.modules.code_exec.domain.errors import SandboxUnavailableError
from mockos.modules.code_exec.domain.models import ExecutionResult, StageOutput
from mockos.modules.code_exec.persistence.repositories import (
    SqlProblemRepository,
    SqlSubmissionRepository,
)
from mockos.shared.config import Settings
from mockos.shared.db import SessionFactory
from mockos.shared.di import ServiceRegistry
from mockos.shared.events import EventBus
from mockos.shared.ratelimit import limiter
from mockos.shared.types import Language, Phase, SessionId, SessionStatus, UserId

from .conftest import SEEDS_ROOT, DbGate, insert_session


class EchoRunner:
    """Sandbox stand-in: echoes stdin. Never contacts Piston."""

    def __init__(self, *, down: bool = False) -> None:
        self.down = down

    async def execute(self, language: Language, source: str, stdin: str) -> ExecutionResult:
        if self.down:
            raise SandboxUnavailableError("down")
        return ExecutionResult(run=StageOutput(stdout=stdin, exit_code=0))

    async def language_versions(self) -> dict[Language, str]:
        if self.down:
            raise SandboxUnavailableError("down")
        return {Language.PYTHON: "3.12.0"}


async def _setup(
    sf: SessionFactory,
    owner: UserId,
    *,
    phase: Phase | None = Phase.CODING,
    down: bool = False,
) -> tuple[SessionId, DbGate, Callable[[ServiceRegistry, EventBus], None]]:
    await load_problems(SEEDS_ROOT, SqlProblemRepository(sf))
    session_id = SessionId(await insert_session(sf, owner))
    gate = DbGate()
    gate.put(session_id, owner, phase=phase)
    problems = SqlProblemRepository(sf)
    catalog = await problems.list_catalog()
    await problems.assign_if_absent(session_id, catalog[0].problem_id)

    def register(registry: ServiceRegistry, bus: EventBus) -> None:
        service = CodeExecService(
            gate=gate,
            problems=problems,
            submissions=SqlSubmissionRepository(sf),
            runner=EchoRunner(down=down),
            bus=bus,
            policy=ExecutionPolicy(min_interval_ms=0, sync_wait_s=2.0),
        )
        registry.register(CodeExecService, service)

    return session_id, gate, register


async def test_get_problem_returns_visible_samples_only(
    api_client_factory, clean_db, make_user, auth_headers
) -> None:
    """FR-CODE-1, FR-CODE-3: statement, starters and visible samples; no hidden data."""
    owner = await make_user()
    session_id, _, register = await _setup(clean_db, owner)
    async with api_client_factory(register) as client:
        r = await client.get(f"/sessions/{session_id}/problem", headers=auth_headers(owner))
    assert r.status_code == 200
    body = r.json()
    cases = await SqlProblemRepository(clean_db).list_cases(UUID(body["problem_id"]))
    visible = sorted(c.name for c in cases if not c.hidden and c.size_class is None)
    assert sorted(s["name"] for s in body["samples"]) == visible
    assert visible
    assert {s["language"] for s in body["starter_code"]} == {lang.value for lang in Language}
    assert "SECRET" not in r.text


async def test_run_and_submit_return_results_without_hidden_io(
    api_client_factory, clean_db, make_user, auth_headers
) -> None:
    """FR-CODE-3, FR-CODE-4: run = visible results; submit = hidden names/verdicts only."""
    owner = await make_user()
    session_id, _, register = await _setup(clean_db, owner)
    async with api_client_factory(register) as client:
        run = await client.post(
            f"/sessions/{session_id}/code/run",
            json={"language": "python", "source": "print(1)"},
            headers=auth_headers(owner),
        )
        submit = await client.post(
            f"/sessions/{session_id}/code/submit",
            json={"language": "python", "source": "print(1)"},
            headers=auth_headers(owner),
        )
    assert run.status_code == 200
    assert run.json()["status"] == "ok"
    assert submit.status_code == 200
    submitted = submit.json()
    assert submitted["kind"] == "submit"
    assert submitted["tests"]
    for test in submitted["tests"]:
        assert test["stdout"] is None
        assert test["stderr"] is None
        assert test["expected"] is None
    assert "SECRET" not in submit.text


async def test_submission_read_is_owner_only_and_returns_404_for_others(
    api_client_factory, clean_db, make_user, auth_headers
) -> None:
    """Ownership: user B gets 404 for user A's submission."""
    owner = await make_user()
    intruder = await make_user()
    session_id, _, register = await _setup(clean_db, owner)
    async with api_client_factory(register) as client:
        created = await client.post(
            f"/sessions/{session_id}/code/run",
            json={"language": "python", "source": "x"},
            headers=auth_headers(owner),
        )
        sid = created.json()["submission_id"]
        own = await client.get(f"/submissions/{sid}", headers=auth_headers(owner))
        other = await client.get(f"/submissions/{sid}", headers=auth_headers(intruder))
    assert own.status_code == 200
    assert other.status_code == 404
    assert other.json()["code"] == "not_found"


async def test_other_users_session_routes_are_404(
    api_client_factory, clean_db, make_user, auth_headers
) -> None:
    """Ownership: problem, run and submit on another user's session are 404."""
    owner = await make_user()
    intruder = await make_user()
    session_id, _, register = await _setup(clean_db, owner)
    async with api_client_factory(register) as client:
        headers = auth_headers(intruder)
        problem = await client.get(f"/sessions/{session_id}/problem", headers=headers)
        run = await client.post(
            f"/sessions/{session_id}/code/run",
            json={"language": "python", "source": "x"},
            headers=headers,
        )
        submit = await client.post(
            f"/sessions/{session_id}/code/submit",
            json={"language": "python", "source": "x"},
            headers=headers,
        )
    assert problem.status_code == run.status_code == submit.status_code == 404


async def test_wrong_phase_is_409(api_client_factory, clean_db, make_user, auth_headers) -> None:
    owner = await make_user()
    session_id, _, register = await _setup(clean_db, owner, phase=Phase.DSA)
    async with api_client_factory(register) as client:
        r = await client.post(
            f"/sessions/{session_id}/code/submit",
            json={"language": "python", "source": "x"},
            headers=auth_headers(owner),
        )
    assert r.status_code == 409
    assert r.json()["code"] == "wrong_phase"


async def test_inactive_session_is_409(
    api_client_factory, clean_db, make_user, auth_headers
) -> None:
    owner = await make_user()
    session_id, gate, register = await _setup(clean_db, owner)
    gate.put(session_id, owner, status=SessionStatus.ENDED, phase=Phase.CODING)
    async with api_client_factory(register) as client:
        r = await client.post(
            f"/sessions/{session_id}/code/run",
            json={"language": "python", "source": "x"},
            headers=auth_headers(owner),
        )
    assert r.status_code == 409
    assert r.json()["code"] == "session_not_active"


async def test_empty_source_is_422(api_client_factory, clean_db, make_user, auth_headers) -> None:
    owner = await make_user()
    session_id, _, register = await _setup(clean_db, owner)
    async with api_client_factory(register) as client:
        r = await client.post(
            f"/sessions/{session_id}/code/run",
            json={"language": "python", "source": ""},
            headers=auth_headers(owner),
        )
    assert r.status_code == 422


async def test_languages_is_public_and_falls_back_when_sandbox_down(
    api_client_factory, clean_db, make_user
) -> None:
    """FR-CODE-2: GET /languages needs no token and still answers when Piston is down."""
    owner = await make_user()
    _, _, register = await _setup(clean_db, owner, down=True)
    async with api_client_factory(register) as client:
        r = await client.get("/languages")
    assert r.status_code == 200
    assert len(r.json()["languages"]) == len(Language)


async def test_submission_id_is_uuid_string(
    api_client_factory, clean_db, make_user, auth_headers
) -> None:
    owner = await make_user()
    session_id, _, register = await _setup(clean_db, owner)
    async with api_client_factory(register) as client:
        r = await client.post(
            f"/sessions/{session_id}/code/submit",
            json={"language": "python", "source": "x"},
            headers=auth_headers(owner),
        )
    UUID(r.json()["submission_id"])


async def test_run_and_submit_share_the_rate_limit_bucket(
    api_client_factory, clean_db, make_user, auth_headers, monkeypatch
) -> None:
    """SECURITY.md §3: run/submit are limited by RATE_LIMIT_CODE (429 rate_limited).

    The per-session interval is disabled here so only the slowapi limit can trigger.
    """
    owner = await make_user()
    session_id, _, register = await _setup(clean_db, owner)
    tight = Settings(APP_ENV="test", RATE_LIMIT_CODE="1/minute", _env_file=None)  # type: ignore[call-arg]
    monkeypatch.setattr(code_exec_router, "get_settings", lambda: tight)
    body = {"language": "python", "source": "x"}
    limiter.reset()
    try:
        async with api_client_factory(register) as client:
            limiter.enabled = True
            headers = auth_headers(owner)
            first = await client.post(
                f"/sessions/{session_id}/code/run", json=body, headers=headers
            )
            second = await client.post(
                f"/sessions/{session_id}/code/submit", json=body, headers=headers
            )
    finally:
        limiter.enabled = False
        limiter.reset()
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"
