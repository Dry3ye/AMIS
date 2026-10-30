"""Smoke-test an installed wheel, not the checkout.

CI builds the wheel from the sdist, installs it into a separate environment,
and runs this script from outside the repository. This catches missing package
assets and broken distribution metadata that editable installs can hide.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import atos
from atos.ai.prompts.library import PromptLibrary
from atos.db.migrate import MIGRATIONS_DIR
from fastapi.testclient import TestClient


def main() -> None:
    checkout = Path(__file__).resolve().parents[1]
    installed = Path(atos.__file__).resolve()
    if installed.is_relative_to(checkout):
        raise AssertionError(f"Imported the checkout rather than the installed wheel: {installed}")

    migrations = sorted(MIGRATIONS_DIR.glob("*.sql"))
    assert len(migrations) >= 3, f"Packaged migrations missing: {MIGRATIONS_DIR}"
    expected_version = max(int(path.stem.split("_")[0]) for path in migrations)
    assert {template.name for template in PromptLibrary().list()} >= {
        "trade_review",
        "hypothesis_critique",
        "regime_assessment",
        "parameter_sensitivity",
    }
    package_root = installed.parent
    assert (package_root / "strat/statarb/pairs/manifest.yaml").is_file()
    assert (package_root / "strat/statarb/pairs/docs/module.md").is_file()

    with TemporaryDirectory(prefix="atos-wheel-smoke-") as temp:
        db_path = Path(temp) / "atos.db"
        env = {**os.environ, "ATOS_DB_PATH": str(db_path)}
        result = subprocess.run(
            [sys.executable, "-m", "atos.cli", "db", "init", "--db-path", str(db_path)],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
        assert f"version {expected_version}" in result.stdout
        with sqlite3.connect(db_path) as conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
            assert {"schema_version", "event_log", "runs", "journal_entries"} <= tables
            assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == (
                expected_version
            )

        os.environ["ATOS_DB_PATH"] = str(db_path)
        # Import after setting the database override; lifespan must use the isolated DB.
        from atos.main import app

        with TestClient(app) as client:
            health = client.get("/api/v1/health")
            assert health.status_code == 200
            assert health.json()["database"] == str(db_path)
            backtest = client.post("/api/v1/backtest", json={"n_flat": 180})
            assert backtest.status_code == 201, backtest.text
            run_id = backtest.json()["run_id"]
            assert client.get(f"/api/v1/runs/{run_id}").status_code == 200

    print(f"Installed wheel smoke test passed: {installed}")


if __name__ == "__main__":
    main()
