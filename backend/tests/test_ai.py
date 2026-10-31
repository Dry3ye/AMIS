"""Tests for ATOS AI Subsystem (Phase 9)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from atos.ai import (
    PromptLibrary,
    PromptTemplate,
    RAGIndex,
    SimpleEmbedder,
    create_default_library,
    create_research_rag,
)
from atos.ai.lmstudio.client import LMStudioConfig

# Shared temp directory for tests that need file persistence
_test_tmp_dir: tempfile.TemporaryDirectory | None = None


def get_test_tmp() -> Path:
    global _test_tmp_dir
    if _test_tmp_dir is None:
        _test_tmp_dir = tempfile.TemporaryDirectory()
    return Path(_test_tmp_dir.name)


def cleanup_test_tmp() -> None:
    global _test_tmp_dir
    if _test_tmp_dir:
        try:
            _test_tmp_dir.cleanup()
        except Exception:
            pass
        _test_tmp_dir = None


def test_prompt_library_defaults():
    # Use a fresh library with no persisted files
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "prompts"
        lib = create_default_library(root)
        assert len(lib.list()) == 4
        names = {p.name for p in lib.list()}
        assert names == {
            "trade_review",
            "hypothesis_critique",
            "regime_assessment",
            "parameter_sensitivity",
        }


@pytest.mark.parametrize(
    "existing",
    ["personal unparseable notes", "---\nname: other\nversion: 1\n---\ncustom body"],
)
def test_default_prompt_seeding_never_overwrites_existing_user_files(
    tmp_path: Path, existing: str
) -> None:
    root = tmp_path / "prompts"
    root.mkdir()
    conflict = root / "trade_review.v1.md"
    conflict.write_text(existing, encoding="utf-8")
    lib = create_default_library(root)
    assert conflict.read_text(encoding="utf-8") == existing
    assert lib.get("trade_review", 1) is None
    assert lib.get("hypothesis_critique", 1) is not None


def test_prompt_template_render():
    t = PromptTemplate(
        name="test",
        version=1,
        template="Hello {name}, value is {value}",
        parameters=["name", "value"],
    )
    rendered = t.render(name="World", value=42)
    assert rendered == "Hello World, value is 42"

    with pytest.raises(ValueError):
        t.render(name="World")  # missing value


def test_prompt_library_register_and_get(tmp_path):
    lib = PromptLibrary(tmp_path / "prompts")
    t = PromptTemplate(name="custom", version=2, template="Test {x}", parameters=["x"])
    lib.register(t)
    got = lib.get("custom", 2)
    assert got is not None
    assert got.template == "Test {x}"
    assert got.version == 2
    # latest version
    got_latest = lib.get("custom")
    assert got_latest is not None
    assert got_latest.version == 2


def test_exclusive_prompt_registration_preserves_existing_template(tmp_path: Path) -> None:
    lib = PromptLibrary(tmp_path / "prompts")
    original = PromptTemplate(name="custom", version=1, template="original")
    replacement = PromptTemplate(name="custom", version=1, template="replacement")
    lib.register(original)
    with pytest.raises(FileExistsError):
        lib.register(replacement, overwrite=False)
    assert lib.get("custom", 1) == original
    loaded = PromptLibrary(lib.root).get("custom", 1)
    assert loaded is not None
    assert loaded.template == "original"


def test_prompt_library_persistence():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "prompts"
        lib = PromptLibrary(root)
        t = PromptTemplate(name="persist", version=1, template="Saved {x}", parameters=["x"])
        lib.register(t)
        # New library instance should load from disk
        lib2 = PromptLibrary(root)
        loaded = lib2.get("persist", 1)
        assert loaded is not None
        assert loaded.template == "Saved {x}"


def test_simple_embedder():
    emb = SimpleEmbedder(dim=128)
    v1 = emb.embed("hello world")
    v2 = emb.embed("hello world")
    v3 = emb.embed("different text")

    assert len(v1) == 128
    assert v1 == v2  # deterministic
    assert v1 != v3  # different text -> different embedding

    # Check normalization (roughly unit length)
    norm = sum(x * x for x in v1) ** 0.5
    assert abs(norm - 1.0) < 0.01


def test_rag_index_add_and_search():
    tmp_dir = get_test_tmp()
    db = tmp_dir / "test_rag_search.db"
    idx = RAGIndex(db)
    from atos.ai.rag.index import Document

    # Use very distinct content for hash-based embedder
    doc1 = Document(
        doc_id="a",
        content="AAAAAAAAAA statistical arbitrage pairs trading",
        metadata={"type": "note"},
    )
    doc2 = Document(
        doc_id="b", content="BBBBBBBBBB risk management position sizing", metadata={"type": "note"}
    )
    idx.add(doc1)
    idx.add(doc2)

    results = idx.search("statistical arbitrage AAAAAAAAAA", k=2)
    assert len(results) == 2
    # The hash embedder may not rank semantically, just verify both returned
    doc_ids = {r[0].doc_id for r in results}
    assert doc_ids == {"a", "b"}


def test_rag_index_metadata_filter():
    tmp_dir = get_test_tmp()
    db = tmp_dir / "test_rag_filter.db"
    idx = RAGIndex(db)
    from atos.ai.rag.index import Document

    doc1 = Document(doc_id="a", content="pairs trading", metadata={"strategy": "statarb"})
    doc2 = Document(doc_id="b", content="momentum trading", metadata={"strategy": "momentum"})
    idx.add(doc1)
    idx.add(doc2)

    results = idx.search("trading", k=10, metadata_filter={"strategy": "statarb"})
    assert len(results) == 1
    assert results[0][0].doc_id == "a"


def test_rag_index_metadata_filter_tags_array():
    tmp_dir = get_test_tmp()
    db = tmp_dir / "test_rag_tags.db"
    idx = RAGIndex(db)
    from atos.ai.rag.index import Document

    doc1 = Document(doc_id="a", content="pairs trading", metadata={"tags": ["stat_arb", "etf"]})
    doc2 = Document(
        doc_id="b", content="momentum trading", metadata={"tags": ["momentum", "crypto"]}
    )
    idx.add(doc1)
    idx.add(doc2)

    results = idx.search("trading", k=10, metadata_filter={"tags": "stat_arb"})
    assert len(results) == 1
    assert results[0][0].doc_id == "a"


def test_research_rag_ingest_and_query():
    tmp_dir = get_test_tmp()
    db = tmp_dir / "test_research_rag.db"
    rag = create_research_rag(db)

    note = """# Hypothesis: ETF Twin Arb
        
Thesis: XLK and XLF are cointegrated because they share large cap tech exposure.
Entry: z-score > 2 on 100-bar rolling spread
Exit: z-score < 0.5
Risk: 1% equity per trade, max 5 concurrent pairs"""

    doc_ids = rag.ingest_note("hyp.etf_twin.v1", note, source="research", tags=["stat_arb", "etf"])
    assert len(doc_ids) > 0

    results = rag.query("cointegrated ETF", k=3)
    assert len(results) > 0
    assert results[0][0].metadata["note_id"] == "hyp.etf_twin.v1"

    context = rag.build_context(results)
    assert "ETF Twin Arb" in context
    assert "Source 1" in context


def test_lmstudio_config():
    cfg = LMStudioConfig(base_url="http://localhost:1234/v1", model="test-model")
    assert cfg.base_url == "http://localhost:1234/v1"
    assert cfg.model == "test-model"


def teardown_module():
    cleanup_test_tmp()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
