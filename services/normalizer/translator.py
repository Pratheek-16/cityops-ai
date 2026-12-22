"""Provider-backed complaint translation with Redis caching."""

import hashlib
from typing import Any, Protocol

from services.common.config import get_settings
from services.common.llm import LLMAdapter, LLMProviderError
from services.common.schemas import LanguageCode


class TranslationCache(Protocol):
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str) -> None: ...


class TranslationUnavailableError(RuntimeError):
    """Translation could not be completed by the configured provider."""


class RedisTranslationCache:
    """Shared Redis cache used by API and worker processes."""

    def __init__(self, client: Any | None = None, ttl_seconds: int = 2_592_000) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Translation-cache TTL must be positive.")
        if client is None:
            from redis import Redis

            client = Redis.from_url(get_settings().redis_url, decode_responses=True)
        self.client = client
        self.ttl_seconds = ttl_seconds

    def get(self, key: str) -> str | None:
        return self.client.get(key)

    def set(self, key: str, value: str) -> None:
        self.client.setex(key, self.ttl_seconds, value)


class Translator:
    """Translate non-English complaints with the configured provider and shared cache."""

    def __init__(
        self,
        cache: TranslationCache | None = None,
        llm_translate_fn=None,
        llm: LLMAdapter | None = None,
    ) -> None:
        self.cache = cache or RedisTranslationCache()
        self.llm_translate_fn = llm_translate_fn
        self.llm = llm or LLMAdapter()

    def _cache_key(self, text: str, lang: LanguageCode) -> str:
        digest = hashlib.sha256(f"{lang.value}:{text}".encode("utf-8")).hexdigest()
        return f"cityops:translation:{lang.value}:{digest}"

    def translate(self, masked_text: str, lang: LanguageCode) -> tuple[str, bool]:
        """Return a real provider translation or an explicit unavailable error."""
        if lang == LanguageCode.EN:
            return masked_text, False

        key = self._cache_key(masked_text, lang)
        cached = self.cache.get(key)
        if cached is not None:
            return cached, True

        try:
            if self.llm_translate_fn is not None:
                translated = self.llm_translate_fn(masked_text, lang.value)
            else:
                translated = self.llm.translate_text(masked_text, lang.value)
        except LLMProviderError as exc:
            raise TranslationUnavailableError(
                f"Translation is unavailable for language {lang.value!r}."
            ) from exc

        translated = translated.strip()
        if not translated:
            raise TranslationUnavailableError("Translation provider returned empty text.")
        self.cache.set(key, translated)
        return translated, True
