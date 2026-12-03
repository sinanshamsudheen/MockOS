"""Export the API contracts deterministically:

* ``server/openapi.json``      — FastAPI OpenAPI (consumed by Kubb in the client)
* ``server/schemas/realtime.json`` — JSON Schema for RTVI server/client messages

Run: ``uv run python scripts/export_contracts.py`` (``--check`` fails on drift).
Needs no env vars, network or secrets.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OPENAPI_PATH = ROOT / "openapi.json"
REALTIME_PATH = ROOT / "schemas" / "realtime.json"


def build_openapi() -> dict[str, Any]:
    from mockos.main import create_app
    from mockos.shared.config import Settings

    app = create_app(Settings(APP_ENV="prod", _env_file=None))  # type: ignore[call-arg]
    return app.openapi()


def build_realtime() -> dict[str, Any]:
    from mockos.modules.voice.api.realtime_schemas import (
        client_message_adapter,
        server_message_adapter,
    )

    defs: dict[str, Any] = {}
    unions: dict[str, Any] = {}
    for name, adapter in (
        ("ServerMessage", server_message_adapter),
        ("ClientMessage", client_message_adapter),
    ):
        schema = adapter.json_schema(ref_template="#/$defs/{model}", mode="serialization")
        defs.update(schema.pop("$defs", {}))
        unions[name] = schema
    defs.update(unions)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://mockos.dev/schemas/realtime.json",
        "title": "MockOSRealtime",
        "description": "RTVI server-message `data` payloads (ServerMessage) and client-message "
        "payloads (ClientMessage: RTVI `t` = `type`, `d` = remaining fields).",
        "anyOf": [{"$ref": "#/$defs/ServerMessage"}, {"$ref": "#/$defs/ClientMessage"}],
        "$defs": dict(sorted(defs.items())),
    }


def _dump(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail if files are out of date")
    args = parser.parse_args()
    outputs = {OPENAPI_PATH: _dump(build_openapi()), REALTIME_PATH: _dump(build_realtime())}
    stale = [p for p, text in outputs.items() if not p.exists() or p.read_text() != text]
    if args.check:
        for p in stale:
            print(f"out of date: {p.relative_to(ROOT)}", file=sys.stderr)
        return 1 if stale else 0
    for p, text in outputs.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        print(f"wrote {p.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
