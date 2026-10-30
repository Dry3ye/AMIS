"""ATOS AI Subsystem — LM Studio client for local LLM inference (Phase 9)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx


@dataclass(frozen=True)
class LMStudioConfig:
    """LM Studio server configuration."""

    base_url: str = "http://localhost:1234/v1"
    model: str = "local-model"
    timeout: float = 60.0
    max_tokens: int = 2048
    temperature: float = 0.1


class LMStudioClient:
    """Client for LM Studio OpenAI-compatible API."""

    def __init__(self, config: LMStudioConfig | None = None) -> None:
        self.config = config or LMStudioConfig()
        self._client: httpx.Client | None = None
        self._async_client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(base_url=self.config.base_url, timeout=self.config.timeout)
        return self._client

    def _get_async_client(self) -> httpx.AsyncClient:
        if self._async_client is None:
            self._async_client = httpx.AsyncClient(
                base_url=self.config.base_url, timeout=self.config.timeout
            )
        return self._async_client

    def close(self) -> None:
        if self._client:
            self._client.close()
            self._client = None
        if self._async_client:
            # Can't close async client synchronously; user should call aclose()
            pass

    async def aclose(self) -> None:
        if self._async_client:
            await self._async_client.aclose()
            self._async_client = None
        if self._client:
            self._client.close()
            self._client = None

    def chat(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """Send a chat completion request and return the parsed response."""
        payload = self._payload(messages, model, temperature, max_tokens, stream=False)
        resp = self._get_client().post("/chat/completions", json=payload)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def stream(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Stream chat completion chunks."""
        payload = self._payload(messages, model, temperature, max_tokens, stream=True)
        return self._stream_chat(payload)

    def _payload(
        self,
        messages: list[dict[str, str]],
        model: str | None,
        temperature: float | None,
        max_tokens: int | None,
        *,
        stream: bool,
    ) -> dict[str, Any]:
        return {
            "model": model or self.config.model,
            "messages": messages,
            "temperature": temperature if temperature is not None else self.config.temperature,
            "max_tokens": max_tokens or self.config.max_tokens,
            "stream": stream,
        }

    def _stream_chat(self, payload: dict[str, Any]) -> Iterator[dict[str, Any]]:
        with self._get_client().stream("POST", "/chat/completions", json=payload) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if line.startswith("data: "):
                    data = line[6:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        yield json.loads(data)
                    except json.JSONDecodeError:
                        pass

    async def achat(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> dict[str, Any]:
        """Async chat completion."""
        payload = self._payload(messages, model, temperature, max_tokens, stream=False)
        resp = await self._get_async_client().post("/chat/completions", json=payload)
        resp.raise_for_status()
        return cast(dict[str, Any], resp.json())

    def astream(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Async streaming chat completion."""
        payload = self._payload(messages, model, temperature, max_tokens, stream=True)
        return self._astream_chat(payload)

    async def _astream_chat(self, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        async with self._get_async_client().stream(
            "POST", "/chat/completions", json=payload
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data = line[6:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        yield json.loads(data)
                    except json.JSONDecodeError:
                        pass

    def list_models(self) -> list[str]:
        """List available models."""
        resp = self._get_client().get("/models")
        resp.raise_for_status()
        data = resp.json()
        return [m["id"] for m in data.get("data", [])]

    def health_check(self) -> bool:
        """Check if LM Studio server is reachable."""
        try:
            resp = self._get_client().get("/models", timeout=5.0)
            return resp.status_code == 200
        except Exception:
            return False


class ATOSAI:
    """High-level AI interface combining PromptLibrary, RAG, and LM Studio."""

    def __init__(
        self,
        prompt_library: Any = None,
        rag: Any = None,
        lm_client: LMStudioClient | None = None,
        lm_config: LMStudioConfig | None = None,
    ) -> None:
        self.prompts = prompt_library
        self.rag = rag
        self.lm = lm_client or LMStudioClient(lm_config)

    def review_trade(
        self,
        hypothesis_id: str,
        strategy: str,
        entry_price: float,
        exit_price: float,
        side: str,
        pnl: float,
        rationale: str,
    ) -> dict[str, Any]:
        """Generate AI trade review for journal."""
        if self.prompts is None:
            return {"error": "PromptLibrary not configured"}

        prompt = self.prompts.render(
            "trade_review",
            hypothesis_id=hypothesis_id,
            strategy=strategy,
            entry_price=entry_price,
            exit_price=exit_price,
            side=side,
            pnl=pnl,
            rationale=rationale,
        )

        resp = self.lm.chat(
            [
                {
                    "role": "system",
                    "content": "You are an institutional trade reviewer. Output only valid JSON.",
                },
                {"role": "user", "content": prompt},
            ]
        )

        try:
            content = resp["choices"][0]["message"]["content"]
            return cast(dict[str, Any], json.loads(content))
        except Exception as e:
            return {"error": f"Failed to parse review: {e}", "raw": resp}

    def critique_hypothesis(
        self,
        hypothesis_id: str,
        thesis: str,
        entry_logic: str,
        exit_logic: str,
        risk_params: str,
        universe: str,
    ) -> dict[str, Any]:
        """Pre-deployment hypothesis critique."""
        if self.prompts is None:
            return {"error": "PromptLibrary not configured"}

        prompt = self.prompts.render(
            "hypothesis_critique",
            hypothesis_id=hypothesis_id,
            thesis=thesis,
            entry_logic=entry_logic,
            exit_logic=exit_logic,
            risk_params=risk_params,
            universe=universe,
        )

        resp = self.lm.chat(
            [
                {
                    "role": "system",
                    "content": "You are a quant research reviewer. Output only valid JSON.",
                },
                {"role": "user", "content": prompt},
            ]
        )

        try:
            content = resp["choices"][0]["message"]["content"]
            return cast(dict[str, Any], json.loads(content))
        except Exception as e:
            return {"error": f"Failed to parse critique: {e}", "raw": resp}

    def assess_regime(
        self,
        strategy: str,
        current_metrics: str,
        historical_metrics: str,
        lookback_days: int = 30,
    ) -> dict[str, Any]:
        """Assess market regime for strategy."""
        if self.prompts is None:
            return {"error": "PromptLibrary not configured"}

        prompt = self.prompts.render(
            "regime_assessment",
            strategy=strategy,
            current_metrics=current_metrics,
            historical_metrics=historical_metrics,
            lookback_days=lookback_days,
        )

        resp = self.lm.chat(
            [
                {"role": "system", "content": "You are a regime analyst. Output only valid JSON."},
                {"role": "user", "content": prompt},
            ]
        )

        try:
            content = resp["choices"][0]["message"]["content"]
            return cast(dict[str, Any], json.loads(content))
        except Exception as e:
            return {"error": f"Failed to parse assessment: {e}", "raw": resp}

    def answer_with_rag(self, question: str, k: int = 5, **filters: Any) -> dict[str, Any]:
        """Answer a question using RAG + LLM."""
        if self.rag is None:
            return {"error": "RAG not configured"}

        results = self.rag.query(question, k=k, **filters)
        context = self.rag.build_context(results)

        prompt = f"""Answer using ONLY the provided context. Cite sources inline like [Source 1].

Context:
{context}

Question: {question}

Answer:"""

        resp = self.lm.chat(
            [
                {
                    "role": "system",
                    "content": (
                        "You are a research assistant. Answer only from context. Cite sources."
                    ),
                },
                {"role": "user", "content": prompt},
            ]
        )

        try:
            content = resp["choices"][0]["message"]["content"]
            return {
                "answer": content,
                "sources": [
                    {"doc_id": doc.doc_id, "metadata": doc.metadata, "score": score}
                    for doc, score in results
                ],
            }
        except Exception as e:
            return {"error": f"Failed to parse answer: {e}", "raw": resp}


def create_atos_ai(
    prompts_root: Path | None = None,
    rag_db: Path | None = None,
    lm_config: LMStudioConfig | None = None,
) -> ATOSAI:
    """Create a fully configured ATOSAI instance."""
    from atos.ai.prompts.library import create_default_library
    from atos.ai.rag.index import create_research_rag

    if lm_config is None:
        from atos.config import current_settings

        settings = current_settings()
        lm_config = LMStudioConfig(
            base_url=str(settings.lm_base_url),
            model=settings.lm_model,
            timeout=settings.lm_timeout,
        )

    prompts = create_default_library(prompts_root)
    rag = create_research_rag(rag_db)
    lm = LMStudioClient(lm_config)
    return ATOSAI(prompt_library=prompts, rag=rag, lm_client=lm)
