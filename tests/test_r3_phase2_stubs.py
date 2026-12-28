"""Unit tests for Round-3 Phase 2 stub-model safety guards."""

import pytest

from services.common.config import get_settings
from services.common.embeddings import (
    StubHashEmbedder,
    build_embedder,
    validate_stub_models_for_env,
)


def test_2_1_stub_models_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "embedding_backend", "hash")
    monkeypatch.setattr(settings, "allow_stub_models", True)
    with pytest.raises(RuntimeError, match="production"):
        validate_stub_models_for_env()


def test_2_1_stub_models_require_explicit_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "embedding_backend", "hash")
    monkeypatch.setattr(settings, "allow_stub_models", False)
    with pytest.raises(RuntimeError, match="ALLOW_STUB_MODELS"):
        validate_stub_models_for_env()


def test_2_1_build_embedder_returns_stub_when_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "embedding_backend", "hash")
    monkeypatch.setattr(settings, "allow_stub_models", True)
    emb = build_embedder()
    assert isinstance(emb, StubHashEmbedder)
    vec = emb.embed("Road damaged near bus stand")
    assert len(vec) == emb.dim
