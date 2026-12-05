"""LLM access. One factory; chat model is OpenAI-compatible and provider-agnostic."""
from __future__ import annotations

import json
import re
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage

from .config import get_settings


class MockChatModel:
    """Deterministic offline stand-in used for load tests and unit tests."""

    def __init__(self, temperature: float = 0.0):
        self.temperature = temperature

    def invoke(self, messages: list[BaseMessage] | str, **_: Any) -> AIMessage:
        text = messages if isinstance(messages, str) else "\n".join(str(m.content) for m in messages)
        lines = [l for l in text.splitlines() if l.startswith("- ") and "[Source:" in l]
        body = "\n".join(lines[:10]) or "Insufficient evidence in the knowledge graph."
        return AIMessage(content=body, usage_metadata={"input_tokens": len(text) // 4, "output_tokens": len(body) // 4, "total_tokens": (len(text) + len(body)) // 4})


def get_llm(temperature: float | None = None, fallback: bool = False):
    s = get_settings()
    temp = s.synthesis_temperature if temperature is None else temperature
    if s.mock_llm or not s.openrouter_api_key:
        return MockChatModel(temp)
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        model=s.fallback_model if fallback else s.llm_model,
        api_key=s.openrouter_api_key,
        base_url=s.llm_base_url,
        temperature=temp,
        timeout=60,
        max_retries=1,
    )


def extract_json(text: str) -> Any:
    """Parse the first JSON object/array in an LLM reply."""
    m = re.search(r"(\{.*\}|\[.*\])", text, re.S)
    if not m:
        raise ValueError("no JSON in model output")
    return json.loads(m.group(1))
