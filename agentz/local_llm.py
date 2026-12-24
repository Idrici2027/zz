"""Local OpenAI-compatible model adapter for LM Studio and llama.cpp."""

from __future__ import annotations

import os
from urllib.request import urlopen

from .llm_model import OpenAICompatibleModel


class LocalOpenAICompatibleModel(OpenAICompatibleModel):
    """Use a loopback-only OpenAI-compatible server as a local model."""

    is_local = True

    def __init__(
        self,
        *,
        endpoint: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 120.0,
        opener=None,
    ) -> None:
        super().__init__(
            api_key=os.environ.get("AGENTZ_LOCAL_MODEL_API_KEY", "lm-studio"),
            endpoint=endpoint
            or os.environ.get(
                "AGENTZ_LOCAL_MODEL_ENDPOINT",
                "http://127.0.0.1:1234/v1/chat/completions",
            ),
            model=model or os.environ.get("AGENTZ_LOCAL_MODEL", "qwen2.5-coder-1.5b-instruct"),
            timeout_seconds=timeout_seconds,
            opener=opener or urlopen,
            local=True,
        )


__all__ = ["LocalOpenAICompatibleModel"]
