"""Contract tests: committed OpenAPI/realtime exports are fresh and follow API.md §1."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))

import export_contracts  # noqa: E402

PUBLIC_OPS = {
    "ops_get_health",
    "ops_get_readiness",
    "interview_list_modes",
    "code_exec_list_languages",
    "evaluation_get_shared_report",
}
MODULES = ("identity", "interview", "voice", "agents", "evaluation", "code_exec", "corpus", "ops")


@pytest.fixture(scope="module")
def openapi() -> dict[str, object]:
    return export_contracts.build_openapi()


def test_committed_openapi_matches_fresh_export(openapi: dict[str, object]) -> None:
    committed = json.loads(export_contracts.OPENAPI_PATH.read_text())
    assert committed == json.loads(export_contracts._dump(openapi)), (
        "openapi.json is stale: run `uv run python scripts/export_contracts.py`"
    )


def test_committed_realtime_schema_matches_fresh_export() -> None:
    committed = json.loads(export_contracts.REALTIME_PATH.read_text())
    assert committed == json.loads(export_contracts._dump(export_contracts.build_realtime()))


def _operations(openapi: dict[str, object]) -> list[dict[str, object]]:
    paths = openapi["paths"]
    assert isinstance(paths, dict)
    return [op for item in paths.values() for op in item.values()]


def test_operation_ids_follow_module_verb_noun(openapi: dict[str, object]) -> None:
    pattern = re.compile(rf"^({'|'.join(MODULES)})_[a-z]+(_[a-z]+)+$")
    ids = [str(op["operationId"]) for op in _operations(openapi)]
    assert len(ids) == len(set(ids))
    bad = [i for i in ids if not pattern.match(i)]
    assert not bad, bad


def test_all_paths_are_versioned(openapi: dict[str, object]) -> None:
    paths = openapi["paths"]
    assert isinstance(paths, dict)
    assert all(p.startswith("/api/v1/") for p in paths)


def test_only_public_routes_skip_auth(openapi: dict[str, object]) -> None:
    for op in _operations(openapi):
        has_auth = bool(op.get("security"))
        assert has_auth == (op["operationId"] not in PUBLIC_OPS), op["operationId"]


def test_problem_details_schema_published(openapi: dict[str, object]) -> None:
    components = openapi["components"]
    assert isinstance(components, dict)
    problem = components["schemas"]["Problem"]
    assert {"type", "title", "status", "code"} <= set(problem["required"])


def test_realtime_unions_are_discriminated() -> None:
    defs = export_contracts.build_realtime()["$defs"]
    for name in ("ServerMessage", "ClientMessage"):
        assert defs[name]["discriminator"]["propertyName"] == "type"
    for key, schema in defs.items():
        if key.endswith("Message") and "type" in schema.get("properties", {}):
            assert "type" in schema["required"], f"{key}.type must be required"
    server_types = {
        defs[k]["properties"]["type"]["const"]
        for k in defs
        if k.endswith("Message") and "type" in defs[k].get("properties", {})
    }
    assert {
        "agent.state",
        "phase.change",
        "metrics.update",
        "code.open",
        "code.result",
        "session.notice",
        "tts.fallback",
        "session.ending",
        "client.ready",
        "editor.focus",
        "candidate.request_repeat",
        "candidate.end_session",
    } <= server_types
