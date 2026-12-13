#!/usr/bin/env python3
"""Generate frontend API contracts from the FastAPI OpenAPI schema.

The frontend hand-writes its request/response types today. That works until a
field is renamed on the server, at which point TypeScript still compiles and the
UI renders `undefined` for a value that exists (this happened once already with
`max_drawdown`, see the M0-M4 handoff).

This script emits a single generated file with, for every research endpoint:

* the path and method
* the success status
* the operation id
* the request and response component names, when declared

and for every component schema the required/optional property names and JSON
types. That is enough for a test to fail when the server's shape drifts from
what the committed file says, which is the actual point: a stale contract is a
build error, not a runtime surprise.

Deliberately not a full client generator. Emitting TypeScript interfaces from
OpenAPI means handling nullable unions, $ref cycles, enums and inline objects;
a partial generator that is silently wrong is worse than the small hand-written
client. The guard is on the *shape*, which is what drifts.

Usage:
    python scripts/gen_api_contracts.py            # write the file
    python scripts/gen_api_contracts.py --check    # exit 1 if stale
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
OUTPUT = REPO_ROOT / "frontend" / "src" / "contracts.ts"

HEADER = """\
// GENERATED FILE - do not edit by hand.
// Regenerate with:  python scripts/gen_api_contracts.py
// Verified by:      backend/tests/test_api_contracts.py
//
// This file pins the shape of the research API so a server-side rename breaks
// the build instead of rendering "undefined" in the UI.
"""


def load_schema() -> dict[str, Any]:
    """Import the app and return its OpenAPI document.

    The import happens here rather than at module import time so ``--check``
    can report a clear error when the backend package is not installed.
    """
    sys.path.insert(0, str(REPO_ROOT / "backend"))
    from atos.main import app  # noqa: PLC0415 - deliberate late import

    return app.openapi()


def _ref_name(schema: dict[str, Any]) -> str | None:
    ref = schema.get("$ref")
    if isinstance(ref, str):
        return ref.rsplit("/", 1)[-1]
    return None


def _body_schema(operation: dict[str, Any]) -> dict[str, Any] | None:
    payload = operation.get("requestBody", {}).get("content", {})
    for media in payload.values():
        if "schema" in media:
            return media["schema"]
    return None


def _response_schema(operation: dict[str, Any]) -> dict[str, Any] | None:
    for code in sorted(operation.get("responses", {})):
        entry = operation["responses"][code]
        for media in entry.get("content", {}).values():
            if "schema" in media:
                return media["schema"]
    return None


def build_contract(document: dict[str, Any]) -> dict[str, Any]:
    """Reduce the OpenAPI document to the facts the frontend depends on."""
    endpoints: list[dict[str, Any]] = []
    for path in sorted(document.get("paths", {})):
        for method in sorted(document["paths"][path]):
            operation = document["paths"][path][method]
            if not isinstance(operation, dict):
                continue
            codes = sorted(operation.get("responses", {}))
            success = next((code for code in codes if code.startswith("2")), None)
            request_schema = _body_schema(operation)
            response_schema = _response_schema(operation)
            endpoints.append(
                {
                    "path": path,
                    "method": method.upper(),
                    "operation_id": operation.get("operationId", ""),
                    "success_status": success,
                    "request": _ref_name(request_schema) if request_schema else None,
                    "response": _ref_name(response_schema) if response_schema else None,
                }
            )

    components: dict[str, Any] = {}
    for name, schema in sorted(document.get("components", {}).get("schemas", {}).items()):
        if "$ref" in schema:
            components[name] = {"kind": "ref", "target": _ref_name(schema)}
            continue
        if "enum" in schema:
            components[name] = {"kind": "enum", "values": schema["enum"]}
            continue
        properties = schema.get("properties", {})
        components[name] = {
            "kind": "object",
            "required": sorted(schema.get("required", [])),
            "properties": {
                key: _type_of(value) for key, value in sorted(properties.items())
            },
            "additional_properties": schema.get("additionalProperties"),
        }
    return {"endpoints": endpoints, "components": components}


def _type_of(schema: dict[str, Any]) -> str:
    """A compact, stable rendering of one property's type."""
    if "$ref" in schema:
        return f"ref:{_ref_name(schema)}"
    if "anyOf" in schema:
        parts = [_type_of(item) for item in schema["anyOf"]]
        return "|".join(sorted(set(parts)))
    if "allOf" in schema and len(schema["allOf"]) == 1:
        return _type_of(schema["allOf"][0])
    value = schema.get("type", "any")
    if isinstance(value, list):
        value = "|".join(sorted(value))
    if value == "array":
        items = schema.get("items", {})
        return f"array<{_type_of(items)}>"
    return str(value)


def render(contract: dict[str, Any]) -> str:
    lines = [HEADER, ""]
    lines.append("export interface EndpointContract {")
    lines.append("  path: string;")
    lines.append("  method: string;")
    lines.append("  operationId: string;")
    lines.append("  successStatus: string | null;")
    lines.append("  request: string | null;")
    lines.append("  response: string | null;")
    lines.append("}")
    lines.append("")
    lines.append("export interface ComponentContract {")
    lines.append("  name: string;")
    lines.append("  kind: string;")
    lines.append("  required: string[];")
    lines.append("  properties: Record<string, string>;")
    lines.append("}")
    lines.append("")
    lines.append("export const API_ENDPOINTS: EndpointContract[] = [")
    for endpoint in contract["endpoints"]:
        lines.append("  {")
        lines.append(f'    path: {json.dumps(endpoint["path"])},')
        lines.append(f'    method: {json.dumps(endpoint["method"])},')
        lines.append(f'    operationId: {json.dumps(endpoint["operation_id"])},')
        lines.append(f'    successStatus: {json.dumps(endpoint["success_status"])},')
        lines.append(f'    request: {json.dumps(endpoint["request"])},')
        lines.append(f'    response: {json.dumps(endpoint["response"])},')
        lines.append("  },")
    lines.append("];")
    lines.append("")
    lines.append("export const API_COMPONENTS: ComponentContract[] = [")
    for name, component in contract["components"].items():
        lines.append("  {")
        lines.append(f'    name: {json.dumps(name)},')
        lines.append(f'    kind: {json.dumps(component["kind"])},')
        required = json.dumps(component.get("required", []))
        lines.append(f"    required: {required},")
        properties = json.dumps(component.get("properties", {}), sort_keys=True)
        lines.append(f"    properties: {properties} as Record<string, string>,")
        lines.append("  },")
    lines.append("];")
    lines.append("")
    return "\n".join(lines)


def generate() -> str:
    return render(build_contract(load_schema()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero if the committed contracts.ts is stale",
    )
    args = parser.parse_args(argv)

    text = generate()
    if args.check:
        if not OUTPUT.exists():
            print(f"{OUTPUT} is missing; run: python scripts/gen_api_contracts.py")
            return 1
        if OUTPUT.read_text(encoding="utf-8") != text:
            print(
                "frontend/src/contracts.ts is stale: the API shape changed.\n"
                "Regenerate with: python scripts/gen_api_contracts.py"
            )
            return 1
        print("contracts.ts is current")
        return 0

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
