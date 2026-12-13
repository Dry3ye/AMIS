"""CLI diagnostics must not replace or expose the command's stdout result."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from atos import cli
from atos.config import LoggingSettings, Settings
from atos.db.migrate import migration_versions
from pydantic import ValidationError


def _environment(**overrides: str) -> dict[str, str]:
    result = {
        key: value for key, value in os.environ.items() if not key.upper().startswith("ATOS_")
    }
    result.update(overrides)
    return result


def test_importing_app_does_not_configure_process_logging(tmp_path: Path) -> None:
    script = (
        "import logging\n"
        "root, package = logging.getLogger(), logging.getLogger('atos')\n"
        "before = (list(root.handlers), root.level, list(package.handlers), package.level, "
        "package.propagate)\n"
        "import atos.main\n"
        "after = (list(root.handlers), root.level, list(package.handlers), package.level, "
        "package.propagate)\n"
        "assert before == after\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        check=True,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=_environment(),
    )
    assert result.stdout == result.stderr == ""


def test_cli_stdout_is_preserved_and_diagnostics_are_json(tmp_path: Path) -> None:
    db = tmp_path / "SECRET-DATABASE.db"
    result = subprocess.run(
        [sys.executable, "-m", "atos.cli", "db", "init", "--db-path", str(db)],
        check=True,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=_environment(ATOS_LOG_LEVEL="info"),
    )
    assert result.stdout.startswith("Schema migrated -> ")
    assert f"version {max(migration_versions())}" in result.stdout
    event = json.loads(result.stderr)
    assert event["event"] == "cli.command_completed"
    assert event["level"] == "INFO"
    assert event["command"] == "db"
    assert event["exit_code"] == 0
    assert "request_id" not in event
    assert "SECRET-DATABASE" not in result.stderr
    assert "invalid-but-unrelated" not in result.stderr
    assert db.is_file()


def test_cli_missing_run_keeps_its_nonzero_status_and_user_facing_output(tmp_path: Path) -> None:
    db = tmp_path / "atos.db"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "atos.cli",
            "run",
            "show",
            "--run-id",
            "SECRET-RUN",
            "--db-path",
            str(db),
        ],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=_environment(ATOS_LOG_LEVEL="INFO"),
    )
    assert result.returncode == 1
    assert result.stdout.strip() == "Run not found: SECRET-RUN"
    event = json.loads(result.stderr)
    assert event["level"] == "WARNING"
    assert event["command"] == "run"
    assert event["exit_code"] == 1
    assert "SECRET-RUN" not in result.stderr


def test_cli_log_level_filters_diagnostics_not_results(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "atos.cli", "db", "init", "--db-path", str(tmp_path / "atos.db")],
        check=True,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=_environment(ATOS_LOG_LEVEL="ERROR"),
    )
    assert f"version {max(migration_versions())}" in result.stdout
    assert result.stderr == ""


def test_cli_help_is_unchanged_and_does_not_emit_json(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "atos.cli", "--help"],
        check=True,
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env=_environment(ATOS_LOG_LEVEL="INFO"),
    )
    assert "usage:" in result.stdout
    assert result.stderr == ""


def test_cli_failure_event_has_type_not_exception_text(
    monkeypatch: pytest.MonkeyPatch, capsys, tmp_path: Path
) -> None:
    def fail(path: Path) -> None:
        raise RuntimeError("SECRET-FAILURE")

    monkeypatch.setattr("atos.cli.migrate", fail)
    with pytest.raises(RuntimeError, match="SECRET-FAILURE"):
        cli.main(["db", "init", "--db-path", str(tmp_path / "atos.db")])
    event = json.loads(capsys.readouterr().err)
    assert event["event"] == "cli.command_failed"
    assert event["error_type"] == "RuntimeError"
    assert "SECRET-FAILURE" not in json.dumps(event)


@pytest.mark.parametrize("level", ["debug", " INFO ", "Warning", "ERROR", "critical"])
def test_log_level_is_normalized_for_api_and_cli(level: str) -> None:
    assert Settings(_env_file=None, log_level=level).log_level == level.strip().upper()
    assert LoggingSettings(_env_file=None, log_level=level).log_level == level.strip().upper()


def test_invalid_log_level_is_rejected_without_printing_input() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, log_level="SECRET-INVALID")
    assert "SECRET-INVALID" not in str(error.value)


def test_log_only_settings_honor_dotenv_and_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("ATOS_LOG_LEVEL=WARNING\n", encoding="utf-8")
    assert LoggingSettings(_env_file=env_file).log_level == "WARNING"
    monkeypatch.setenv("ATOS_LOG_LEVEL", "debug")
    assert LoggingSettings(_env_file=env_file).log_level == "DEBUG"
