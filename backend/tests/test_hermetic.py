"""Guard tests for the audit's Critical Finding C-7.

The suite must not write to the repository: no production database, no prompt
files inside the package. These tests assert the isolation mechanisms that the
rest of the suite relies on.
"""

from __future__ import annotations

from pathlib import Path

from atos.ai.prompts.library import PromptLibrary, create_default_library
from atos.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_PROMPTS = REPO_ROOT / "backend" / "atos" / "ai" / "prompts" / "prompts" / "library"


def test_settings_honour_db_path_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ATOS_DB_PATH", str(tmp_path / "env.db"))
    assert Settings().db_path == tmp_path / "env.db"


def test_settings_default_to_data_dir(tmp_path):
    settings = Settings(data_dir=tmp_path)
    assert settings.db_path == tmp_path / "atos.db"


def test_prompt_library_writes_only_under_given_root(tmp_path):
    root = tmp_path / "prompts"
    lib = PromptLibrary(root)
    create_default_library(root)
    written = sorted(p.name for p in root.glob("*.md"))
    assert written, "default library should persist its templates"
    assert lib.root == root
    # The package directory must not gain files from a test run.
    assert not (PACKAGE_PROMPTS / "custom.v2.md").exists()


def test_client_fixture_is_bound_to_tmp_path(client, tmp_path):
    """The API test client must never resolve to the repository database."""
    database = client.get("/api/v1/health").json()["database"]
    assert database.startswith(str(tmp_path))
