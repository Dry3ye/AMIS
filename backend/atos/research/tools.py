"""Typed internal research tool registry (brief §3).

The point of this module is a *contract*, not a feature. A future OpenAI
function-calling loop or a local Ollama model needs a machine-readable list of
what it may ask for, with validated arguments and no ability to reach anything
else. That is what a registry gives us, and it is why the safety properties are
enforced here rather than trusted to the prompt.

ADR-008 in one sentence: the model may research, and may submit bounded work,
but it has no shell, no broker, no credentials, and no way to publish a
strategy. Each tool below therefore declares a ``mutates`` kind:

* ``read``    — pure query, no persistent side effect
* ``submit``  — enqueues bounded background work (a campaign job)
* ``execute`` — would change the world (orders, credentials, publication)

``execute`` tools are **forbidden by the registry itself**. A test enumerates
the registry and fails if one appears, so this cannot regress quietly when
someone adds a convenient "place_order" helper six months from now.

Schemas are hand-written JSON Schema rather than generated from pydantic models
because the same dictionary must be pasted into an OpenAI ``tools`` array or an
Ollama ``tools`` array unchanged, and both dialects differ from pydantic's own
output in small, annoying ways. ``validate_arguments`` re-checks with plain
Python so the registry does not depend on an optional jsonschema install.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from atos.errors import ValidationError

PERMITTED_KINDS = ("read", "submit")
FORBIDDEN_KINDS = ("execute",)

# Argument types the validator understands. Kept minimal on purpose: every type
# here has to be expressible in OpenAI and Ollama tool schemas alike.
_TYPES: dict[str, Callable[[Any], bool]] = {
    "string": lambda value: isinstance(value, str),
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
    "boolean": lambda value: isinstance(value, bool),
    "array": lambda value: isinstance(value, (list, tuple)),
    "object": lambda value: isinstance(value, Mapping),
}


@dataclass(frozen=True)
class ToolSpec:
    """One callable the assistant may use, with a provider-neutral schema."""

    name: str
    description: str
    parameters: dict[str, Any]
    kind: str = "read"
    handler: Callable[..., Any] | None = field(default=None, repr=False)
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        if not self.name or not self.name.replace("_", "").isalnum():
            raise ValidationError(f"tool name '{self.name}' must be alphanumeric with underscores")
        if not self.description.strip():
            raise ValidationError(f"tool '{self.name}' requires a description")
        if self.parameters.get("type") != "object":
            raise ValidationError(f"tool '{self.name}' parameters must be a JSON object schema")
        if self.kind in FORBIDDEN_KINDS:
            raise ValidationError(
                f"tool '{self.name}' declares kind '{self.kind}', which the research "
                "registry forbids (ADR-008 §2: the model has no execution authority)"
            )
        if self.kind not in PERMITTED_KINDS:
            raise ValidationError(
                f"tool '{self.name}' has unknown kind '{self.kind}'; "
                f"expected one of {', '.join(PERMITTED_KINDS)}"
            )
        if self.handler is None:
            raise ValidationError(f"tool '{self.name}' requires a handler")
        for required in self.parameters.get("required", ()):
            if required not in self.parameters.get("properties", {}):
                raise ValidationError(
                    f"tool '{self.name}' requires '{required}' but does not declare it"
                )

    # ---- provider dialects ------------------------------------------------
    def to_openai(self) -> dict[str, Any]:
        """OpenAI ``tools`` entry."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def to_ollama(self) -> dict[str, Any]:
        """Ollama tool entry (same shape today, kept separate so a divergence
        between the two dialects is a one-line change rather than a scatter)."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "kind": self.kind,
            "parameters": self.parameters,
            "timeout_seconds": self.timeout_seconds,
        }


class ToolRegistry:
    """An immutable-by-registration set of tools with argument validation."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, tool: ToolSpec) -> None:
        if tool.name in self._tools:
            raise ValidationError(f"tool '{tool.name}' is already registered")
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError as exc:
            raise ValidationError(
                f"unknown tool '{name}'; available: {', '.join(sorted(self._tools))}"
            ) from exc

    def names(self) -> list[str]:
        return sorted(self._tools)

    def tools(self) -> list[ToolSpec]:
        return [self._tools[name] for name in self.names()]

    def openai_schema(self) -> list[dict[str, Any]]:
        return [tool.to_openai() for tool in self.tools()]

    def ollama_schema(self) -> list[dict[str, Any]]:
        return [tool.to_ollama() for tool in self.tools()]

    def describe(self) -> list[dict[str, Any]]:
        return [tool.to_dict() for tool in self.tools()]

    def call(self, name: str, arguments: Mapping[str, Any] | None = None) -> Any:
        """Validate arguments and run the tool."""
        tool = self.get(name)
        payload = dict(arguments or {})
        validate_arguments(tool, payload)
        assert tool.handler is not None
        return tool.handler(**payload)


def validate_arguments(tool: ToolSpec, arguments: Mapping[str, Any]) -> None:
    """Check required keys, unknown keys and primitive types."""
    properties: Mapping[str, Any] = tool.parameters.get("properties", {})
    unknown = [key for key in arguments if key not in properties]
    if unknown:
        raise ValidationError(f"tool '{tool.name}' got unknown argument(s): {', '.join(unknown)}")
    missing = [key for key in tool.parameters.get("required", ()) if key not in arguments]
    if missing:
        raise ValidationError(
            f"tool '{tool.name}' is missing required argument(s): {', '.join(missing)}"
        )
    for key, value in arguments.items():
        declared = properties[key].get("type")
        checker = _TYPES.get(str(declared))
        if checker is None:
            raise ValidationError(
                f"tool '{tool.name}' argument '{key}' declares unsupported type '{declared}'"
            )
        if value is None and properties[key].get("nullable"):
            continue
        if not checker(value):
            raise ValidationError(
                f"tool '{tool.name}' argument '{key}' must be {declared}, "
                f"got {type(value).__name__}"
            )
        choices = properties[key].get("enum")
        if choices is not None and value not in choices:
            raise ValidationError(
                f"tool '{tool.name}' argument '{key}' must be one of {', '.join(map(str, choices))}"
            )


def _object(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


def build_registry(
    *,
    list_datasets: Callable[..., Any],
    list_runs: Callable[..., Any],
    get_run_report: Callable[..., Any],
    get_trades: Callable[..., Any],
    evaluate_trades: Callable[..., Any],
    list_hypotheses: Callable[..., Any],
    list_campaigns: Callable[..., Any],
    submit_campaign_job: Callable[..., Any],
) -> ToolRegistry:
    """Assemble the research registry from injected service functions.

    Injection keeps this module free of imports from ``services`` (the layer
    order is api -> services -> runtime -> kernel -> domain), and makes each tool
    trivially testable with a stub.
    """
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="list_datasets",
            description=(
                "List imported datasets with their instrument, timeframe, bar count, "
                "checksum and provenance origin (synthetic/imported/verified). Use this "
                "before running anything: a synthetic dataset proves software behaviour, "
                "not a market edge."
            ),
            parameters=_object(
                {
                    "instrument_id": {
                        "type": "string",
                        "description": "Optional canonical instrument filter, e.g. XAUUSD",
                    },
                    "origin": {
                        "type": "string",
                        "enum": ["synthetic", "imported", "verified"],
                        "description": "Optional provenance filter",
                    },
                }
            ),
            handler=list_datasets,
        )
    )
    registry.register(
        ToolSpec(
            name="list_runs",
            description=(
                "List stored research runs (newest first) with status, instrument, model "
                "and headline metrics. Failed and incomplete runs are included."
            ),
            parameters=_object(
                {
                    "instrument_id": {"type": "string", "description": "Optional filter"},
                    "limit": {
                        "type": "integer",
                        "description": "Maximum rows to return (default 20)",
                    },
                }
            ),
            handler=list_runs,
        )
    )
    registry.register(
        ToolSpec(
            name="get_run_report",
            description=(
                "Fetch the full persisted report for one run: signals, trades, rejects, "
                "timeouts, gross and net P&L, profit factor, expectancy, drawdowns and "
                "coverage, broken down by model and session."
            ),
            parameters=_object(
                {"run_id": {"type": "string", "description": "Run id, e.g. run.e2b88cd4deb7"}},
                ["run_id"],
            ),
            handler=get_run_report,
        )
    )
    registry.register(
        ToolSpec(
            name="get_trades",
            description=(
                "Fetch the closed trade ledger for a run, including per-trade spread, "
                "slippage and fees so cost sensitivity can be computed."
            ),
            parameters=_object(
                {
                    "run_id": {"type": "string", "description": "Run id"},
                    "model": {
                        "type": "string",
                        "enum": ["opening_break", "trend_pullback", "sweep_reclaim"],
                        "description": "Optional model filter",
                    },
                    "limit": {"type": "integer", "description": "Maximum rows (default 500)"},
                },
                ["run_id"],
            ),
            handler=get_trades,
        )
    )
    registry.register(
        ToolSpec(
            name="evaluate_trades",
            description=(
                "Score a trade list: net P&L, profit factor, expectancy in cash and R, "
                "drawdown, streaks and a seeded bootstrap confidence interval. Use this "
                "instead of eyeballing numbers, and read the interval: a point estimate "
                "without one hides the sample size."
            ),
            parameters=_object(
                {
                    "run_id": {"type": "string", "description": "Run whose trades to score"},
                    "resamples": {
                        "type": "integer",
                        "description": "Bootstrap resamples (default 1000, capped at 20000)",
                    },
                    "scheme": {
                        "type": "string",
                        "enum": ["trade", "day"],
                        "description": "Resample individual trades or whole session days",
                    },
                },
                ["run_id"],
            ),
            handler=evaluate_trades,
        )
    )
    registry.register(
        ToolSpec(
            name="list_hypotheses",
            description=(
                "List pre-registered hypotheses with their phase (explore/confirm), kill "
                "criteria and cost model. A strategy without a hypothesis fails review "
                "(ADR-005)."
            ),
            parameters=_object(
                {"model": {"type": "string", "description": "Optional model id filter"}}
            ),
            handler=list_hypotheses,
        )
    )
    registry.register(
        ToolSpec(
            name="list_campaigns",
            description=(
                "List research campaigns with their budgets and remaining trial allowance. "
                "Read the full trial history before promoting anything."
            ),
            parameters=_object(
                {
                    "status": {
                        "type": "string",
                        "enum": ["open", "closed"],
                        "description": "Optional status filter",
                    }
                }
            ),
            handler=list_campaigns,
        )
    )
    registry.register(
        ToolSpec(
            name="submit_campaign_job",
            description=(
                "Queue bounded background work (optimise, walk-forward, monte-carlo) inside "
                "a campaign. The job runs against the declared budgets and can be cancelled. "
                "This does not execute trades and cannot raise its own budget."
            ),
            parameters=_object(
                {
                    "campaign_id": {"type": "string", "description": "Target campaign"},
                    "job_type": {
                        "type": "string",
                        "enum": ["optimise", "walk_forward", "monte_carlo"],
                        "description": "Kind of research job",
                    },
                    "max_trials": {
                        "type": "integer",
                        "description": (
                            "Trial budget for this job; clamped to the campaign's remaining budget"
                        ),
                    },
                },
                ["campaign_id", "job_type"],
            ),
            kind="submit",
            handler=submit_campaign_job,
        )
    )
    return registry


def assert_no_execution_tools(registry: ToolRegistry) -> None:
    """Safety assertion for tests and startup: nothing may execute or mutate.

    A read tool that writes is not caught by this (that would need a syscall
    sandbox), but the category check does catch the realistic mistake: someone
    adding ``place_order`` or ``write_strategy`` and marking it ``execute``.
    """
    forbidden = [tool.name for tool in registry.tools() if tool.kind not in PERMITTED_KINDS]
    if forbidden:
        raise ValidationError(
            f"research registry contains forbidden tool(s): {', '.join(forbidden)}"
        )
