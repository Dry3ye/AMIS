"""Read a local Atlas index. Source text is evidence only."""

import hashlib
import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any

from atos.errors import ValidationError
from atos.strat.session.studio import Rule

FIELDS = """f.id,f.name,f.kind,f.repo,f.path,f.tags,f.terms,f.sha256,f.paired,
(SELECT commit_hash FROM sources WHERE substr(repo,instr(repo,'/')+1)=f.repo) AS commit_hash"""
JOIN = " FROM files f JOIN search ON search.id=f.id "
# Ordered mapping. Only supported Studio concepts can enter a simulation.
PATTERNS = (
    ("trigger", "rejection", r"sweep|rejection|false[ _-]?break"),
    ("trigger", "breakout", r"breakout|opening[ _-]?range|donchian"),
    ("trigger", "reversion", r"reversion|oversold|overbought"),
    ("trigger", "momentum", r"momentum|rate[ _-]?of[ _-]?change"),
    ("trigger", "reversion", r"\brsi\b|relative strength index"),
    ("average", "sma20", r"\bsma\b|simple moving average"),
    ("oscillator", "cutler14", r"\brsi\b|relative strength index"),
    ("structure", "choch", r"choch|change of character"),
    ("structure", "bos", r"\bbos\b|break of structure"),
    ("confirmation", "engulfing", r"engulf"),
    ("confirmation", "fvg", r"\bfvg\b|fair[ _-]?value[ _-]?gap"),
    ("zone", "retest", r"supply.{0,10}demand|order[ _-]?block"),
    ("bias", "H1", r"\bH1\b|timeframe_h1"),
    ("bias", "M15", r"\bM15\b|timeframe_m15"),
    ("management", "breakeven", r"break[ _-]?even"),
)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    root = Path(os.getenv("ATOS_ATLAS_ROOT", "~/projects/AMIS-Atlas")).expanduser()
    try:
        with closing(
            sqlite3.connect((root / "local/atlas.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            yield db
    except sqlite3.Error as exc:
        raise ValidationError(
            "Set ATOS_ATLAS_ROOT to the Atlas checkout, run make index there and restart the API."
        ) from exc


def search(q: str, kind: str, offset: int) -> list[dict[str, Any]]:
    words = re.findall(r"\w+", q)
    if not 1 <= len(words) <= 10:
        raise ValidationError("Enter one to ten search words")
    with connect() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT " + FIELDS + JOIN + "WHERE search MATCH ? AND (?='' OR f.kind=?) "
                "ORDER BY rank,f.id LIMIT 21 OFFSET ?",
                (" AND ".join('"' + w + '"' for w in words), kind, kind, offset),
            )
        ]


def blend(ids: list[str]) -> dict[str, Any]:
    if not 1 <= len(set(ids)) == len(ids) <= 3:
        raise ValidationError("Select one to three distinct Atlas records")
    values: dict[str, Any] = {}
    sources = []
    with connect() as db:
        for key in ids:
            row = db.execute(
                "SELECT "
                + FIELDS
                + ",substr(search.body,1,60000) AS body "
                + JOIN
                + "WHERE f.id=? AND search.id=?",
                (key, key),
            ).fetchone()
            if not row:
                raise ValidationError("Atlas record missing. Search again.")
            info = dict(row)
            body = info.pop("body")
            evidence = []
            for field, value, pattern in PATTERNS:
                match = re.search(pattern, info["name"] + "\n" + body, re.I)
                if match:
                    used = field not in values
                    evidence.append(dict(field=field, value=value, match=match.group(), used=used))
                    if used:
                        values[field] = value
            lines = [
                line.strip()[:200]
                for line in body.splitlines()
                if re.search(
                    r"strategy\.(entry|exit|close)|cross(over|under)|buy_signal|sell_signal|enter_long|setholdings|stoploss|takeprofit",
                    line,
                    re.I,
                )
            ]
            sources.append(dict(**info, evidence=evidence, lines=lines[:10]))
    if "confirmation" in values:
        values.update(version="v2", wait_bars=6)
    rule = Rule.model_validate(values)
    digest = hashlib.sha256(repr((sources, rule.model_dump())).encode()).hexdigest()
    return dict(
        sources=sources,
        rule=rule.model_dump(),
        hypothesis=rule.hypothesis(),
        digest=digest,
        supported=bool(values),
    )
