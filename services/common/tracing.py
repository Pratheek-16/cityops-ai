"""Fail-open, payload-free Langfuse instrumentation."""

import logging
import os
from collections.abc import Callable
from typing import Any, TypeVar

from services.common.config import get_settings

logger = logging.getLogger(__name__)
F = TypeVar("F", bound=Callable[..., Any])


def traced(name: str) -> Callable[[F], F]:
    """Apply a Langfuse span only when configured, without capturing complaint data."""

    def decorate(function: F) -> F:
        settings = get_settings()
        if not settings.langfuse_public_key or not settings.langfuse_secret_key:
            return function

        try:
            os.environ.setdefault("LANGFUSE_PUBLIC_KEY", settings.langfuse_public_key)
            os.environ.setdefault("LANGFUSE_SECRET_KEY", settings.langfuse_secret_key)
            os.environ.setdefault("LANGFUSE_HOST", settings.langfuse_host)
            from langfuse import observe

            return observe(
                name=name,
                capture_input=False,
                capture_output=False,
            )(function)
        except Exception as exc:  # noqa: BLE001 - tracing must never break application work
            logger.warning("Langfuse instrumentation disabled (%s).", type(exc).__name__)
            return function

    return decorate
