"""ATOS AI Subsystem — Prompt Library (Phase 9)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PromptTemplate:
    """A versioned, parameterized prompt template."""

    name: str
    version: int
    template: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    # Parameters expected in the template as {param_name}
    parameters: list[str] = field(default_factory=list)

    def render(self, **kwargs: Any) -> str:
        """Render the template with provided parameters."""
        missing = set(self.parameters) - set(kwargs.keys())
        if missing:
            raise ValueError(f"Missing parameters: {missing}")
        return self.template.format(**kwargs)

    @property
    def id(self) -> str:
        return f"prompt.{self.name}.v{self.version}"


class PromptLibrary:
    """Registry of versioned prompt templates with file-backed storage."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or Path(__file__).parent / "prompts" / "library"
        self.root.mkdir(parents=True, exist_ok=True)
        self._templates: dict[str, PromptTemplate] = {}
        self._load_all()

    def _load_all(self) -> None:
        for file in self.root.glob("*.md"):
            try:
                self._load_file(file)
            except Exception:
                pass  # skip invalid files

    def _load_file(self, file: Path) -> None:
        content = file.read_text(encoding="utf-8")
        # Parse frontmatter-like header
        lines = content.split("\n")
        if not lines[0].startswith("---"):
            return
        end = next((i for i, ln in enumerate(lines[1:], 1) if ln.startswith("---")), -1)
        if end == -1:
            return
        header = "\n".join(lines[1:end])
        body = "\n".join(lines[end + 1 :])

        # Simple header parsing
        name = ""
        version = 1
        description = ""
        tags: list[str] = []
        parameters: list[str] = []
        for line in header.split("\n"):
            if line.startswith("name:"):
                name = line.split(":", 1)[1].strip()
            elif line.startswith("version:"):
                version = int(line.split(":", 1)[1].strip())
            elif line.startswith("description:"):
                description = line.split(":", 1)[1].strip()
            elif line.startswith("tags:"):
                tags = [t.strip() for t in line.split(":", 1)[1].split(",")]
            elif line.startswith("parameters:"):
                parameters = [p.strip() for p in line.split(":", 1)[1].split(",")]

        if name:
            self._templates[f"{name}.v{version}"] = PromptTemplate(
                name=name,
                version=version,
                template=body,
                description=description,
                tags=tags,
                parameters=parameters,
            )

    def register(self, template: PromptTemplate, *, overwrite: bool = True) -> None:
        """Register a template and persist to disk."""
        self._save(template, overwrite=overwrite)
        self._templates[f"{template.name}.v{template.version}"] = template

    def _save(self, template: PromptTemplate, *, overwrite: bool = True) -> None:
        header = [
            "---",
            f"name: {template.name}",
            f"version: {template.version}",
            f"description: {template.description}",
            f"tags: {', '.join(template.tags)}",
            f"parameters: {', '.join(template.parameters)}",
            "---",
            "",
        ]
        content = "\n".join(header) + template.template
        file = self.root / f"{template.name}.v{template.version}.md"
        with file.open("w" if overwrite else "x", encoding="utf-8") as stream:
            stream.write(content)

    def get(self, name: str, version: int | None = None) -> PromptTemplate | None:
        """Get a template by name, optionally specific version."""
        if version is not None:
            return self._templates.get(f"{name}.v{version}")
        # Return latest version
        candidates = [t for k, t in self._templates.items() if t.name == name]
        return max(candidates, key=lambda t: t.version) if candidates else None

    def list(self, tag: str | None = None) -> list[PromptTemplate]:
        """List all templates, optionally filtered by tag."""
        templates = list(self._templates.values())
        if tag:
            templates = [t for t in templates if tag in t.tags]
        return sorted(templates, key=lambda t: (t.name, t.version))

    def render(self, name: str, version: int | None = None, **kwargs: Any) -> str:
        """Get and render a template in one call."""
        t = self.get(name, version)
        if t is None:
            raise KeyError(f"Prompt not found: {name}" + (f".v{version}" if version else ""))
        return t.render(**kwargs)


# Default prompts for ATOS
DEFAULT_PROMPTS = [
    PromptTemplate(
        name="trade_review",
        version=1,
        description="Post-trade AI review for journal entry",
        tags=["journal", "review"],
        parameters=[
            "hypothesis_id",
            "strategy",
            "entry_price",
            "exit_price",
            "side",
            "pnl",
            "rationale",
        ],
        template="""You are an institutional trade reviewer. Analyze this closed trade:

**Hypothesis:** {hypothesis_id}
**Strategy:** {strategy}
**Side:** {side}
**Entry:** {entry_price}
**Exit:** {exit_price}
**PnL:** {pnl}
**Original Rationale:** {rationale}

Provide a concise review covering:
1. Did the trade follow the hypothesis?
2. Was risk managed appropriately?
3. What would you do differently?
4. One actionable lesson for the hypothesis author.

Output as structured JSON with fields: adherence, risk_management, improvement, lesson.""",
    ),
    PromptTemplate(
        name="hypothesis_critique",
        version=1,
        description="Pre-deployment critique of a trading hypothesis",
        tags=["research", "hypothesis"],
        parameters=[
            "hypothesis_id",
            "thesis",
            "entry_logic",
            "exit_logic",
            "risk_params",
            "universe",
        ],
        template="""You are a quant research reviewer. Critique this hypothesis before deployment:

**Hypothesis ID:** {hypothesis_id}
**Thesis:** {thesis}
**Entry Logic:** {entry_logic}
**Exit Logic:** {exit_logic}
**Risk Parameters:** {risk_params}
**Universe:** {universe}

Evaluate:
1. Economic rationale — is there a structural edge or just data mining?
2. Stationarity risk — will the relationship persist?
3. Crowding risk — is this widely known/traded?
4. Execution feasibility — can this be traded at size?
5. Kill criteria — are they specific and actionable?

Output JSON: verdict (PASS/CONDITIONAL/FAIL), concerns[], suggestions[], confidence (0-1).""",
    ),
    PromptTemplate(
        name="regime_assessment",
        version=1,
        description="Assess current market regime for strategy suitability",
        tags=["regime", "risk"],
        parameters=[
            "strategy",
            "current_metrics",
            "historical_metrics",
            "lookback_days",
        ],
        template="""Assess whether {strategy} is suitable in the current regime.

**Current Metrics (last {lookback_days} days):**
{current_metrics}

**Historical Baseline:**
{historical_metrics}

Consider: volatility regime, correlation regime, trend strength, liquidity conditions.
Output JSON: regime_type, suitability (HIGH/MEDIUM/LOW), key_factors[], recommended_adjustments[].""",
    ),
    PromptTemplate(
        name="parameter_sensitivity",
        version=1,
        description="Analyze parameter sensitivity for a strategy",
        tags=["research", "optimization"],
        parameters=["strategy", "param_name", "param_values", "metrics_per_value"],  # fmt: skip
        template="""Analyze sensitivity of {strategy} to parameter {param_name}.

**Values tested:** {param_values}
**Metrics per value:** {metrics_per_value}

Identify:
1. Stability regions vs cliff edges
2. Optimal range with confidence
3. Overfitting indicators
4. Robustness recommendation

Output JSON: stable_range, optimal, cliff_edges[], overfitting_risk (LOW/MEDIUM/HIGH), recommendation.""",
    ),
]


def create_default_library(root: Path | None = None) -> PromptLibrary:
    """Create a PromptLibrary with ATOS default prompts."""
    lib = PromptLibrary(root)
    for p in DEFAULT_PROMPTS:
        if lib.get(p.name, p.version) is None:
            try:
                # An unparseable or differently named user file may already
                # occupy this path; never overwrite it while seeding defaults.
                lib.register(p, overwrite=False)
            except FileExistsError:
                pass
    return lib
