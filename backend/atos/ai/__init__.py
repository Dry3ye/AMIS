"""ATOS AI Subsystem (Phase 9): Prompt Library, RAG, LM Studio."""

from atos.ai.lmstudio.client import ATOSAI, LMStudioClient, LMStudioConfig, create_atos_ai
from atos.ai.prompts.library import PromptLibrary, PromptTemplate, create_default_library
from atos.ai.rag.index import RAGIndex, ResearchRAG, SimpleEmbedder, create_research_rag

__all__ = [
    "PromptLibrary",
    "PromptTemplate",
    "create_default_library",
    "RAGIndex",
    "ResearchRAG",
    "SimpleEmbedder",
    "create_research_rag",
    "ATOSAI",
    "LMStudioClient",
    "LMStudioConfig",
    "create_atos_ai",
]
