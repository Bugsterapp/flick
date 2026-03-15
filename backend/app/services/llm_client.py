import logging
from typing import Protocol

import anthropic
from braintrust import init_logger, wrap_anthropic
from braintrust.wrappers.google_genai import setup_genai
from google import genai
from google.genai import types

from app.config import settings

logger = logging.getLogger(__name__)

GEMINI_FLASH = "gemini-3-flash-preview"
GEMINI_PRO = "gemini-3-pro-preview"


class LLMClient(Protocol):
    async def generate(self, prompt: str, *, model: str | None = None) -> str: ...


class GeminiClient:
    def __init__(self, api_key: str):
        setup_genai(project_name="flick")
        self.client = genai.Client(api_key=api_key)
        self.default_model = GEMINI_FLASH

    async def generate(self, prompt: str, *, model: str | None = None) -> str:
        response = self.client.models.generate_content(
            model=model or self.default_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0,
            ),
        )
        return response.text


class AnthropicClient:
    def __init__(self, api_key: str):
        self.client = wrap_anthropic(
            anthropic.Anthropic(api_key=api_key)
        )
        self.default_model = "claude-sonnet-4-20250514"

    async def generate(self, prompt: str, *, model: str | None = None) -> str:
        response = self.client.messages.create(
            model=model or self.default_model,
            max_tokens=4096,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.content[0].text.strip()


def create_llm_client(provider: str | None = None) -> LLMClient:
    provider = provider or settings.LLM_PROVIDER

    if provider == "gemini":
        if not settings.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER is 'gemini'")
        logger.info("Using Gemini LLM provider (model: %s)", GEMINI_FLASH)
        return GeminiClient(api_key=settings.GEMINI_API_KEY)

    if provider == "anthropic":
        if not settings.ANTHROPIC_API_KEY:
            raise ValueError("ANTHROPIC_API_KEY is required when LLM_PROVIDER is 'anthropic'")
        logger.info("Using Anthropic LLM provider")
        return AnthropicClient(api_key=settings.ANTHROPIC_API_KEY)

    raise ValueError(f"Unsupported LLM provider: {provider!r}. Use 'gemini' or 'anthropic'.")
