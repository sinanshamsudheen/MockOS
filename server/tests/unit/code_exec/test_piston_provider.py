"""FR-CODE-3, NFR-LAT-5: Piston client retry rules and verdict mapping (respx)."""

import httpx
import pytest
import respx

from mockos.modules.code_exec.domain.errors import SandboxUnavailableError
from mockos.modules.code_exec.providers.piston import PistonClient
from mockos.shared.types import Language

BASE = "http://piston.test"
RUNTIMES = [
    {"language": "python", "version": "3.12.0", "aliases": ["py"]},
    {"language": "c++", "version": "10.2.0", "aliases": ["cpp"]},
    {"language": "go", "version": "1.16.2", "aliases": []},
]
OK_RUN = {
    "language": "python",
    "version": "3.12.0",
    "run": {"stdout": "42\n", "stderr": "", "code": 0, "signal": None, "output": "42\n"},
}


def _client(http: httpx.AsyncClient | None = None) -> PistonClient:
    return PistonClient(
        BASE,
        timeout_s=5,
        run_timeout_ms=3000,
        compile_timeout_ms=10000,
        memory_limit_bytes=256 * 1024 * 1024,
        retry_wait_s=0.001,
        http=http,
    )


async def test_language_versions_map_piston_names_and_aliases() -> None:
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        versions = await _client().language_versions()
    assert versions == {Language.PYTHON: "3.12.0", Language.CPP: "10.2.0", Language.GO: "1.16.2"}


async def test_execute_sends_version_and_limits_and_maps_stdout() -> None:
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        route = mock.post("/api/v2/execute").respond(json=OK_RUN)
        result = await _client().execute(Language.PYTHON, "print(42)", "")
    body = route.calls.last.request.read()
    assert b'"version":"3.12.0"' in body.replace(b" ", b"")
    assert b"run_timeout" in body
    assert b"run_memory_limit" in body
    assert result.run is not None
    assert result.run.stdout == "42\n"
    assert result.run.timed_out is False
    assert result.compile is None


async def test_timeout_status_is_a_timeout_verdict_input_not_an_error() -> None:
    """FR-CODE-3: a Piston timeout is returned as ``timed_out`` (judged later), not raised."""
    timed_out = {
        "language": "python",
        "version": "3.12.0",
        "run": {"stdout": "", "stderr": "", "code": None, "signal": "SIGKILL", "status": "TO"},
    }
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        mock.post("/api/v2/execute").respond(json=timed_out)
        result = await _client().execute(Language.PYTHON, "while True: pass", "")
    assert result.run is not None
    assert result.run.timed_out is True


async def test_compile_stage_is_parsed_for_compiled_languages() -> None:
    compile_fail = {
        "language": "c++",
        "version": "10.2.0",
        "compile": {"stdout": "", "stderr": "main.cpp:1: error", "code": 1, "signal": None},
    }
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        mock.post("/api/v2/execute").respond(json=compile_fail)
        result = await _client().execute(Language.CPP, "int main(", "")
    assert result.compile is not None
    assert result.compile.exit_code == 1
    assert result.run is None


async def test_retries_connect_errors_then_succeeds() -> None:
    """FR-CODE-3: connection errors are retried (tenacity)."""
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        route = mock.post("/api/v2/execute").mock(
            side_effect=[httpx.ConnectError("refused"), httpx.Response(200, json=OK_RUN)]
        )
        result = await _client().execute(Language.PYTHON, "x", "")
    assert route.call_count == 2
    assert result.run is not None
    assert result.run.stdout == "42\n"


async def test_connect_errors_exhaust_attempts_then_execution_failed() -> None:
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        route = mock.post("/api/v2/execute").mock(side_effect=httpx.ConnectError("refused"))
        with pytest.raises(SandboxUnavailableError):
            await _client().execute(Language.PYTHON, "x", "")
    assert route.call_count == 3


async def test_read_timeout_is_never_retried() -> None:
    """FR-CODE-3: transport timeouts are final (no retry), reported as execution_failed."""
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        route = mock.post("/api/v2/execute").mock(side_effect=httpx.ReadTimeout("slow"))
        with pytest.raises(SandboxUnavailableError):
            await _client().execute(Language.PYTHON, "x", "")
    assert route.call_count == 1


async def test_5xx_is_execution_failed_without_retry() -> None:
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        route = mock.post("/api/v2/execute").respond(status_code=503)
        with pytest.raises(SandboxUnavailableError):
            await _client().execute(Language.PYTHON, "x", "")
    assert route.call_count == 1


async def test_missing_language_is_execution_failed() -> None:
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(
            json=[{"language": "python", "version": "3.12.0", "aliases": []}]
        )
        with pytest.raises(SandboxUnavailableError):
            await _client().execute(Language.GO, "x", "")


async def test_incomplete_runtimes_are_not_cached() -> None:
    """A language installed after startup must become visible without a restart."""
    partial = [{"language": "python", "version": "3.12.0", "aliases": []}]
    with respx.mock(base_url=BASE) as mock:
        route = mock.get("/api/v2/runtimes").mock(
            side_effect=[httpx.Response(200, json=partial), httpx.Response(200, json=RUNTIMES)]
        )
        client = _client()
        first = await client.language_versions()
        second = await client.language_versions()
    assert Language.GO not in first
    assert second[Language.GO] == "1.16.2"
    assert route.call_count == 2


async def test_cpu_time_is_carried_into_the_stage_output() -> None:
    """Scaling prefers the sandbox's run-stage CPU time when Piston reports it (unit VERIFY)."""
    with_cpu = {
        "language": "python",
        "version": "3.12.0",
        "run": {"stdout": "", "stderr": "", "code": 0, "signal": None, "cpu_time": 12.5},
    }
    with respx.mock(base_url=BASE) as mock:
        mock.get("/api/v2/runtimes").respond(json=RUNTIMES)
        mock.post("/api/v2/execute").respond(json=with_cpu)
        result = await _client().execute(Language.PYTHON, "x", "")
    assert result.run is not None
    assert result.run.cpu_time_ms == 12.5
