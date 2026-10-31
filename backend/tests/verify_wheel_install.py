"""Smoke-test an installed wheel, not the checkout.

CI builds the wheel from the sdist, installs it into a separate environment,
and runs this script from outside the repository. This catches missing package
assets and broken distribution metadata that editable installs can hide.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import atos
from atos.ai.prompts.library import PromptLibrary
from atos.db.connection import managed_connection
from atos.db.migrate import MIGRATIONS_DIR
from atos.services.health import LMStudioHealth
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
        # Never inherit a real user's configuration in the distribution smoke test.
        env = {
            key: value for key, value in os.environ.items() if not key.upper().startswith("ATOS_")
        }
        home = Path(temp) / "home"
        default_env = {**env, "HOME": str(home), "USERPROFILE": str(home)}
        default_path = subprocess.run(
            [sys.executable, "-c", "from atos.config import Settings; print(Settings().data_dir)"],
            check=True,
            capture_output=True,
            text=True,
            env=default_env,
            cwd=temp,
        )
        assert Path(default_path.stdout.strip()) == home / ".atos" / "data"
        env["ATOS_DB_PATH"] = str(db_path)
        result = subprocess.run(
            [sys.executable, "-m", "atos.cli", "db", "init", "--db-path", str(db_path)],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
        assert f"version {expected_version}" in result.stdout
        diagnostic = json.loads(result.stderr)
        assert diagnostic["event"] == "cli.command_completed"
        assert diagnostic["command"] == "db"
        with closing(sqlite3.connect(db_path)) as conn, conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master")}
            assert {"schema_version", "event_log", "runs", "journal_entries"} <= tables
            assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == (
                expected_version
            )
        with managed_connection(db_path) as managed:
            assert managed.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        try:
            managed.execute("SELECT 1")
        except sqlite3.ProgrammingError:
            pass  # The installed connection manager closed its handle.
        else:
            raise AssertionError("Managed SQLite connection was not closed")

        for name in list(os.environ):
            if name.upper().startswith("ATOS_"):
                del os.environ[name]
        os.environ["ATOS_DB_PATH"] = str(db_path)
        os.environ["ATOS_DATA_DIR"] = str(Path(temp) / "data")
        # Import after setting the database override; lifespan must use the isolated DB.
        from atos.api.deps import get_atos_ai
        from atos.main import app

        with (
            patch(
                "atos.services.health.check_lm_studio",
                side_effect=lambda settings: LMStudioHealth("unavailable", settings.lm_model),
            ),
            TestClient(app) as client,
        ):
            health = client.get("/api/v1/health")
            assert health.status_code == 200
            assert len(health.headers["x-request-id"]) == 32
            assert health.json()["database"] == str(db_path)
            assert health.json()["checks"]["migrations"]["status"] == "ready"
            backtest = client.post("/api/v1/backtest", json={"n_flat": 180})
            assert backtest.status_code == 201, backtest.text
            run_id = backtest.json()["run_id"]
            assert client.get(f"/api/v1/runs/{run_id}").status_code == 200

            prompts = Path(temp) / "data" / "prompts"
            prompts.mkdir(parents=True)
            existing = prompts / "trade_review.v1.md"
            existing.write_text("preserve user content", encoding="utf-8")
            assistant = get_atos_ai()
            try:
                assert assistant.prompts.root == prompts
                assert assistant.rag.index.db_path == db_path
                assert existing.read_text(encoding="utf-8") == "preserve user content"
                assert assistant.prompts.get("hypothesis_critique") is not None
            finally:
                assistant.lm.close()

        cli = Path(sys.executable).with_name("atos.exe" if os.name == "nt" else "atos")
        listed = subprocess.run(
            [str(cli), "run", "list", "--db-path", str(db_path)],
            check=True,
            capture_output=True,
            text=True,
            env=env,
        )
        assert run_id in listed.stdout
        assert json.loads(listed.stderr)["event"] == "cli.command_completed"

    print(f"Installed wheel smoke test passed: {installed}")


if __name__ == "__main__":
    main()
