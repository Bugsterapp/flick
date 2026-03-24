import asyncio
import base64
import io
import logging
from typing import Protocol

import anthropic
from google import genai
from google.genai import Client as BaseGenAIClient
from google.genai import types
from PIL import Image

from app.config import settings

logger = logging.getLogger(__name__)

_braintrust_enabled = bool(settings.BRAINTRUST_API_KEY)

if _braintrust_enabled:
    from braintrust import init_logger, wrap_anthropic, traced, current_span, start_span
    from braintrust.wrappers.google_genai import wrap_client, wrap_models

    init_logger(project="flick", api_key=settings.BRAINTRUST_API_KEY)
else:
    from functools import wraps

    def traced(fn):
        @wraps(fn)
        async def async_wrapper(*args, **kwargs):
            return await fn(*args, **kwargs)

        @wraps(fn)
        def sync_wrapper(*args, **kwargs):
            return fn(*args, **kwargs)

        import inspect
        if inspect.iscoroutinefunction(fn):
            return async_wrapper
        return sync_wrapper

    class _NoopSpan:
        def log(self, **kwargs): pass
        def export(self): return None
        def permalink(self): return None

    class _NoopSpanCtx:
        def __enter__(self): return _NoopSpan()
        def __exit__(self, *a): pass

    def current_span():
        return _NoopSpan()

    def start_span(**kwargs):
        return _NoopSpanCtx()

GEMINI_FLASH = "gemini-3-flash-preview"
GEMINI_PRO = "gemini-3-pro-preview"

_BRAINTRUST_PAYLOAD_LIMIT = 4 * 1024 * 1024  # 4MB safe margin (hard limit is 6MB)


def _compress_images(
    images: list[bytes],
    quality: int = 70,
    max_width: int = 960,
) -> list[bytes]:
    """Convert PNG screenshots to JPEG, resized to *max_width*."""
    compressed: list[bytes] = []
    total_in = 0
    total_out = 0
    for raw in images:
        total_in += len(raw)
        try:
            img = Image.open(io.BytesIO(raw))
            original_width, original_height = img.width, img.height
            if img.width > max_width:
                ratio = max_width / img.width
                img = img.resize(
                    (max_width, int(img.height * ratio)),
                    Image.LANCZOS,
                )
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality, optimize=True)
            compressed_bytes = buf.getvalue()
            compressed.append(compressed_bytes)
            total_out += len(compressed_bytes)
            logger.info(
                "Image resized/compressed for LLM: %dx%d -> %dx%d, %d bytes -> %d bytes",
                original_width,
                original_height,
                img.width,
                img.height,
                len(raw),
                len(compressed_bytes),
            )
        except Exception:
            logger.warning("Image compression failed, using original (%d bytes)", len(raw))
            compressed.append(raw)
            total_out += len(raw)
    if images:
        logger.info(
            "LLM image payload after compression: %d images, %d bytes -> %d bytes",
            len(images),
            total_in,
            total_out,
        )
    return compressed


class LLMClient(Protocol):
    async def generate(self, prompt: str, *, system: str | None = None, model: str | None = None) -> str: ...

    async def generate_with_images(
        self,
        prompt: str,
        images: list[bytes],
        *,
        system: str | None = None,
        model: str | None = None,
    ) -> str: ...


def _create_genai_client(api_key: str) -> BaseGenAIClient:
    """Create a Google GenAI client, optionally wrapped for Braintrust tracing."""
    if not _braintrust_enabled:
        return BaseGenAIClient(api_key=api_key)

    @wrap_client
    class TracedClient(BaseGenAIClient):
        @property
        def models(self):
            return wrap_models(super().models)

    return TracedClient(api_key=api_key)


def create_gemini_genai_client(api_key: str | None = None) -> BaseGenAIClient:
    """Create a Gemini client with Braintrust wrapping when configured."""
    resolved_api_key = api_key or settings.GEMINI_API_KEY
    if not resolved_api_key:
        raise ValueError("GEMINI_API_KEY is required to create a Gemini client")
    return _create_genai_client(resolved_api_key)


class GeminiClient:
    def __init__(self, api_key: str):
        self.client = create_gemini_genai_client(api_key)
        self._untraced_client = BaseGenAIClient(api_key=api_key)
        self.default_model = GEMINI_FLASH

    async def generate(self, prompt: str, *, system: str | None = None, model: str | None = None) -> str:
        with start_span(name="gemini_generate"):
            response = await asyncio.to_thread(
                self.client.models.generate_content,
                model=model or self.default_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0,
                    system_instruction=system,
                ),
            )
            return response.text

    async def generate_with_images(
        self,
        prompt: str,
        images: list[bytes],
        *,
        system: str | None = None,
        model: str | None = None,
    ) -> str:
        compressed = _compress_images(images)

        parts: list = []
        if system:
            parts.append(types.Part.from_text(text=system + "\n\n"))
        for img in compressed:
            parts.append(types.Part.from_bytes(data=img, mime_type="image/jpeg"))
        parts.append(types.Part.from_text(text=prompt))

        payload_estimate = sum(len(img) for img in compressed) + len(prompt) + len(system or "")
        use_traced = payload_estimate < _BRAINTRUST_PAYLOAD_LIMIT
        if not use_traced:
            logger.warning(
                "Payload ~%.1fMB exceeds Braintrust limit, using untraced client "
                "(%d images, prompt %d chars)",
                payload_estimate / (1024 * 1024), len(compressed), len(prompt),
            )

        client = self.client if use_traced else self._untraced_client
        with start_span(name="gemini_generate_with_images"):
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=model or self.default_model,
                contents=parts,
                config=types.GenerateContentConfig(temperature=0),
            )
            return response.text


class AnthropicClient:
    def __init__(self, api_key: str):
        raw_client = anthropic.Anthropic(api_key=api_key)
        self.client = wrap_anthropic(raw_client) if _braintrust_enabled else raw_client
        self.default_model = "claude-sonnet-4-20250514"

    async def generate(self, prompt: str, *, system: str | None = None, model: str | None = None) -> str:
        kwargs: dict = {
            "model": model or self.default_model,
            "max_tokens": 4096,
            "messages": [{"role": "user", "content": prompt}],
        }
        if system:
            kwargs["system"] = system
        response = self.client.messages.create(**kwargs)
        return response.content[0].text.strip()

    async def generate_with_images(
        self,
        prompt: str,
        images: list[bytes],
        *,
        system: str | None = None,
        model: str | None = None,
    ) -> str:
        compressed = _compress_images(images)
        content: list[dict] = []
        for img in compressed:
            content.append({
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.b64encode(img).decode("ascii"),
                },
            })
        content.append({"type": "text", "text": prompt})

        kwargs: dict = {
            "model": model or self.default_model,
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": content}],
        }
        if system:
            kwargs["system"] = system

        response = self.client.messages.create(**kwargs)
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
