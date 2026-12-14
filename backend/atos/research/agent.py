"""Optional local research stack. Imported only for explicitly enabled campaigns."""

from __future__ import annotations

import json
import math
import random
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module as lib
from pathlib import Path
from typing import Any

from atos.db.connection import managed_connection
from atos.errors import ValidationError
from atos.research.discovery import SPACE, Plan, propose
from atos.services import ideas
from atos.strat.session.studio import Rule

Row = dict[str, Any]


def profile(db: Path, plan: Plan, cut: str) -> Row:
    """No post-cutoff rows enter proposal generation."""
    with managed_connection(db) as conn:
        prices = conn.execute(
            """SELECT occurred_at, close FROM market_bars
            WHERE dataset_id=? AND occurred_at<? ORDER BY occurred_at""",
            (plan.dataset_id, cut),
        ).fetchall()
    if len(prices) < 60:
        raise ValidationError("AI search needs 60 training bars")
    pl = lib("polars")
    frame = pl.DataFrame(prices, schema=["stamp", "close"], orient="row")
    frame = frame.with_columns(pl.col("close").pct_change().alias("change"))
    with lib("duckdb").connect(config={"threads": 1}) as con:
        con.register("bars", lib("pandas").DataFrame(frame.to_dict(as_series=False)))
        volatility = con.execute("SELECT stddev_samp(change) FROM bars").fetchone()[0]
    close = lib("pandas").Series(frame["close"].to_numpy())
    vbt = lib("vectorbt")
    fast = vbt.MA.run(close, window=12).ma
    slow = vbt.MA.run(close, window=48).ma
    # Lag the regime before calculating its subsequent gross returns.
    side = (fast > slow).astype(float).where(slow.notna(), 0).shift(1).fillna(0)
    benchmark = (1 + side * close.pct_change().fillna(0)).prod() - 1
    return dict(
        bars=len(close),
        volatility=round(float(volatility or 0), 8),
        regime="up"
        if fast.iloc[-1] > slow.iloc[-1]
        else "down"
        if fast.iloc[-1] < slow.iloc[-1]
        else "flat",
        ma_gross_pct=round(100 * float(benchmark), 4),
    )


def quality(row: Row) -> float:
    if row["score"] is None:
        return -5.0
    return float(row["score"]) - (
        1
        if row["reason"] in ("insufficient", "coverage", "incomplete", "drawdown", "profit_factor")
        else 0
    )


def fit_model(name: str, x: Any, y: Any, pool: Any, seed: int) -> tuple[Any, Any]:
    """Estimate the trial screen score, never next-bar prices."""
    if name == "trees":
        model = lib("sklearn.ensemble").ExtraTreesRegressor(
            n_estimators=40, random_state=seed, n_jobs=1
        )
    elif name == "xgb":
        model = lib("xgboost").XGBRegressor(
            n_estimators=32, max_depth=3, random_state=seed, n_jobs=1
        )
    else:
        model = lib("lightgbm").LGBMRegressor(
            n_estimators=32,
            num_leaves=5,
            min_child_samples=2,
            verbosity=-1,
            random_state=seed,
            n_jobs=1,
        )
    model.fit(x, y)
    pred = model.predict(pool)
    effects = lib("shap").TreeExplainer(model).shap_values(pool) if name == "trees" else None
    return pred, effects


def rank(rows: list[Row], candidates: list[Rule], seed: int, parallel: bool) -> Row:
    if len(rows) < 8 or len(set(map(quality, rows))) < 2:
        return dict(choice=0)
    np = lib("numpy")
    encoder = lib("sklearn.feature_extraction").DictVectorizer(sparse=False)
    x = encoder.fit_transform([r["rule"] for r in rows])
    y = np.asarray([quality(r) for r in rows])
    pool = encoder.transform([r.model_dump() for r in candidates])
    names = ("trees", "xgb", "lgb")
    if parallel:
        with ThreadPoolExecutor(max_workers=2) as workers:
            futures = [workers.submit(fit_model, n, x, y, pool, seed) for n in names]
            fits = [f.result() for f in futures]
    else:
        fits = [fit_model(n, x, y, pool, seed) for n in names]
    values = np.asarray([p for p, _ in fits])
    scores = values.mean(axis=0) + 0.2 * values.std(axis=0)
    i = int(scores.argmax())
    effects = fits[0][1][i]
    index = int(np.abs(effects).argmax())
    return dict(
        choice=i,
        prediction=round(float(values[:, i].mean()), 5),
        feature=str(encoder.feature_names_[index]),
        effect=round(float(effects[index]), 5),
    )


def options(plan: Plan, rows: list[Row], base: Rule | None) -> list[tuple[Rule, str, str | None]]:
    """Compare an Optuna proposal, evolutionary offspring and exploration."""
    seed = (plan.seed + len(rows)) % (2**31)
    rng = random.Random(seed)
    seen = {r["rule_id"] for r in rows}
    pool: list[tuple[Rule, str, str | None]] = []

    def add(data: Row, label: str, parent: str | None = None) -> None:
        try:
            rule = Rule.model_validate(data)
        except ValueError:
            return
        if rule.key not in seen:
            pool.append((rule, label, parent))
            seen.add(rule.key)

    opt = lib("optuna")
    study = opt.create_study(
        direction="maximize", sampler=opt.samplers.TPESampler(seed=seed, n_startup_trials=4)
    )
    space = {k: opt.distributions.CategoricalDistribution(v) for k, v in SPACE.items()}
    for row in rows:
        params = {k: row["rule"][k] for k in space}
        if all(v in SPACE[k] for k, v in params.items()):
            study.add_trial(
                opt.trial.create_trial(params=params, distributions=space, value=quality(row))
            )
    leaders = lib("deap.tools").selBest([Individual(row) for row in rows], k=min(len(rows), 4))
    for _ in range(3):
        trial = study.ask(fixed_distributions=space)
        add({**(base or Rule()).model_dump(), **trial.params}, "Optuna TPE")
    for _ in range(8):
        mother, father = rng.sample(leaders, 2)
        data = mother.row["rule"].copy()
        for k in rng.sample(list(SPACE), 3):
            data[k] = father.row["rule"][k]
        key = rng.choice(list(SPACE))
        data[key] = rng.choice(SPACE[key])
        add(data, "DEAP crossover", mother.row["rule_id"])
    for j in range(6):
        rule, parent = propose(seed + j, base, rows, explore_context=plan.explore_context)
        add(rule.model_dump(), "Exploration", parent)
    return pool


class Individual:
    def __init__(self, row: Row):
        self.row = row
        self.fitness = quality(row)


class Agent:
    def __init__(self, db: Path, key: str, plan: Plan, inputs: Row):
        self.plan = plan
        self.base = Rule.model_validate(inputs["base"]) if inputs["base"] else None
        self.profile = profile(db, plan, inputs["cut"])
        self.symbol = inputs["context"]["instrument"]
        graph = lib("langgraph.graph")
        builder = graph.StateGraph(dict)
        builder.add_node("generate", self.generate)
        builder.add_node("rank", self.choose)
        builder.add_edge(graph.START, "generate")
        builder.add_edge("generate", "rank")
        builder.add_edge("rank", graph.END)
        self.graph = builder.compile()
        directory = db.parent / "ai-tracking"
        directory.mkdir(parents=True, exist_ok=True)
        self.client = lib("mlflow.tracking").MlflowClient(
            tracking_uri="sqlite:///" + str((directory / "experiments.db").resolve())
        )
        experiment = self.client.get_experiment_by_name("AMIS")
        eid = (
            experiment.experiment_id
            if experiment
            else self.client.create_experiment(
                "AMIS", artifact_location=directory.resolve().as_uri()
            )
        )
        self.run = self.client.create_run(eid, tags={"campaign": key}).info.run_id
        for k in (
            "seed",
            "candidates",
            "provider",
            "risk_usd",
            "capital",
            "min_pf",
            "max_dd_pct",
            "min_trades",
        ):
            self.client.log_param(self.run, k, getattr(plan, k))

    def generate(self, state: Row) -> Row:
        rows = state["rows"]
        n = len(rows)
        if n < 4:
            rule, parent = propose(
                self.plan.seed, self.base, rows, explore_context=self.plan.explore_context
            )
            return {**state, "pool": [(rule, "Initial exploration", parent)]}
        pool = options(self.plan, rows, self.base)
        if n == 4 and self.plan.provider != "offline" and not state["resumed"]:
            # Exactly one advisory request. Never transmit raw bars, IDs or holdout data.
            prompt = json.dumps(
                dict(
                    objective=self.plan.objective,
                    market=self.symbol,
                    context=self.profile,
                    examples=[dict(rule=r["rule"], score=r["score"]) for r in rows],
                    task="Propose one distinct supported rule for this research objective.",
                )
            )
            try:
                draft = ideas.draft(
                    ideas.Idea(
                        provider=self.plan.provider,
                        notes=prompt,
                        cloud_consent=self.plan.cloud_consent,
                    )
                )
                if draft.rule and draft.rule.key not in {r["rule_id"] for r in rows}:
                    return {**state, "pool": [(draft.rule, self.plan.provider, None)]}
                state["advice"] = "No unique supported draft. Used local search."
            except ValidationError:
                state["advice"] = "Adviser unavailable. Used local search."
        return {**state, "pool": pool}

    def choose(self, state: Row) -> Row:
        pool = state["pool"]
        rows = state["rows"]
        meta = rank(rows, [r for r, _, _ in pool], self.plan.seed, self.plan.parallel)
        rule, source, parent = pool[meta.pop("choice")]
        return dict(
            rule=rule,
            parent=parent,
            agent=dict(
                source=source,
                profile=self.profile,
                advice=state.get("advice"),
                tracking=self.run,
                **meta,
            ),
        )

    def log(self, row: Row, trades: list[Row]) -> None:
        equity = [self.plan.capital]
        for trade in trades:
            equity.append(equity[-1] + trade["net_pnl"])
        pd = lib("pandas")
        series = pd.Series(equity, index=pd.date_range("2000-01-01", periods=len(equity)))
        dd = abs(float(lib("quantstats.stats").max_drawdown(series))) * 100
        if not math.isfinite(dd):
            raise ValidationError("Invalid equity series")
        row["closed_dd_pct"] = round(dd, 4)
        for k in ("net", "trades", "score", "closed_dd_pct", "profit_factor"):
            if row.get(k) is not None:
                self.client.log_metric(self.run, k, float(row[k]), step=row["index"])
        self.client.set_tag(self.run, "trial_" + str(row["index"]), row["run_id"])

    def close(self, status: str) -> None:
        self.client.set_terminated(
            self.run,
            status="FINISHED"
            if status == "completed"
            else "FAILED"
            if status == "failed"
            else "KILLED",
        )
