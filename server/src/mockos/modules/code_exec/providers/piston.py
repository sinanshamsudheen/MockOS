"""Piston sandbox client (CODE_EXECUTION.md §1, §5). One ``/api/v2/execute`` call per test.

Verified against the Piston README: ``version`` is required (no ``*`` documented, so
versions come from ``/api/v2/runtimes``); limits are ``run_timeout``, ``compile_timeout``
(ms) and ``run_memory_limit``, ``compile_memory_limit`` (bytes); stages return ``stdout``,
``stderr``, ``code``, ``signal``, ``status`` (``TO`` = timeout). ⚠ VERIFY: ``status``/``signal``
for timeouts is taken as ``TO`` or ``SIGKILL``.

Retries (tenacity) apply to connection-level failures only. Read timeouts, timeout verdicts
and non-2xx responses are never retried. Crashes and transport failures become
``SandboxUnavailableError``, which the service reports as ``execution_failed``.
"""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from mockos.modules.code_exec.domain.errors import SandboxUnavailableError
from mockos.modules.code_exec.domain.models import ExecutionResult, StageOutput
from mockos.shared.types import Language

#: Piston's name for each supported language (C++ is ``c++``).
PISTON_NAMES: dict[Language, str] = {
    Language.PYTHON: "python",
    Language.JAVA: "java",
    Language.CPP: "c++",
    Language.C: "c",
    Language.JAVASCRIPT: "javascript",
    Language.GO: "go",
}
#: File name per language. Java requires the public class ``Main``.
FILE_NAMES: dict[Language, str] = {
    Language.PYTHON: "main.py",
    Language.JAVA: "Main.java",
    Language.CPP: "main.cpp",
    Language.C: "main.c",
    Language.JAVASCRIPT: "main.js",
    Language.GO: "main.go",
}
_TIMEOUT_STATUS = "TO"
_SIGKILL = "SIGKILL"


class _Stage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    stdout: str = ""
    stderr: str = ""
    output: str | None = None
    code: int | None = None
    signal: str | None = None
    status: str | None = None
    message: str | None = None
    cpu_time: float | None = None  # unit not documented by Piston (⚠ VERIFY, assumed ms)


class _ExecuteResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    run: _Stage | None = None
    compile: _Stage | None = None


class _Runtime(BaseModel):
    model_config = ConfigDict(extra="ignore")

    language: str
    version: str
    aliases: list[str] = Field(default_factory=list)


def _to_stage(stage: _Stage | None) -> StageOutput | None:
    if stage is None:
        return None
    return StageOutput(
        stdout=stage.stdout,
        stderr=stage.stderr,
        exit_code=stage.code,
        signal=stage.signal,
        timed_out=stage.status == _TIMEOUT_STATUS or stage.signal == _SIGKILL,
        cpu_time_ms=stage.cpu_time,
    )


class PistonClient:
    """Implements the ``CodeRunner`` port (application/ports.py) over Piston's HTTP API."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float,
        run_timeout_ms: int,
        compile_timeout_ms: int,
        memory_limit_bytes: int,
        retry_attempts: int = 3,
        retry_wait_s: float = 0.2,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._http = http or httpx.AsyncClient(base_url=base_url, timeout=timeout_s)
        self._run_timeout_ms = run_timeout_ms
        self._compile_timeout_ms = compile_timeout_ms
        self._memory_limit_bytes = memory_limit_bytes
        self._retry_attempts = retry_attempts
        self._retry_wait_s = retry_wait_s
        self._versions: dict[Language, str] | None = None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def language_versions(self) -> dict[Language, str]:
        """Installed version per language, cached after the first successful call."""
        if self._versions is not None:
            return dict(self._versions)
        payload = await self._request("GET", "/api/v2/runtimes")
        runtimes = [_Runtime.model_validate(item) for item in _as_list(payload)]
        versions: dict[Language, str] = {}
        for lang, name in PISTON_NAMES.items():
            for runtime in runtimes:
                if runtime.language == name or name in runtime.aliases:
                    versions[lang] = runtime.version
                    break
        if len(versions) == len(PISTON_NAMES):  # cache only a complete map; retry otherwise
            self._versions = versions
        return dict(versions)

    async def execute(self, language: Language, source: str, stdin: str) -> ExecutionResult:
        versions = await self.language_versions()
        if language not in versions:  # a language may have finished installing since startup
            self._versions = None
            versions = await self.language_versions()
        version = versions.get(language)
        if version is None:
            raise SandboxUnavailableError(f"language {language.value} is not installed")
        body: dict[str, Any] = {
            "language": PISTON_NAMES[language],
            "version": version,
            "files": [{"name": FILE_NAMES[language], "content": source}],
            "stdin": stdin,
            "compile_timeout": self._compile_timeout_ms,
            "run_timeout": self._run_timeout_ms,
            "compile_memory_limit": self._memory_limit_bytes,
            "run_memory_limit": self._memory_limit_bytes,
        }
        payload = await self._request("POST", "/api/v2/execute", json=body)
        parsed = _ExecuteResponse.model_validate(payload)
        return ExecutionResult(compile=_to_stage(parsed.compile), run=_to_stage(parsed.run))

    async def _request(self, method: str, path: str, **kwargs: Any) -> object:
        """One logical call. Connection-level errors are retried; everything else is final."""
        try:
            response: httpx.Response | None = None
            async for attempt in AsyncRetrying(
                retry=retry_if_exception_type((httpx.ConnectError, httpx.ConnectTimeout)),
                stop=stop_after_attempt(self._retry_attempts),
                wait=wait_exponential(min=self._retry_wait_s, max=max(self._retry_wait_s, 1.0)),
                reraise=True,
            ):
                with attempt:
                    response = await self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:  # includes ReadTimeout: never retried
            raise SandboxUnavailableError(f"piston {method} {path} failed") from exc
        if response is None or response.status_code >= 300:
            raise SandboxUnavailableError(f"piston {method} {path} returned an error")
        try:
            return response.json()
        except ValueError as exc:
            raise SandboxUnavailableError("piston returned invalid JSON") from exc


def _as_list(payload: object) -> list[object]:
    if not isinstance(payload, list):
        raise SandboxUnavailableError("piston runtimes response is not a list")
    return payload
