"""Workflow node 1: classify using small multilingual classifier with LLM fallback."""

from typing import Any

from models.classifier import MultilingualClassifier
from services.common.config import get_settings
from services.common.llm import LLMAdapter, LLMProviderError


def classify_node(
    state: dict[str, Any],
    classifier: MultilingualClassifier | None = None,
    llm: LLMAdapter | None = None,
) -> dict[str, Any]:
    """Classify complaint from original_text; fall back to LLM if confidence is low."""
    threshold = get_settings().classifier_confidence_threshold
    text = state.get("masked_text") or state["original_text"]
    en_text = state.get("english_translation", "")
    audit = list(state.get("audit_log", []))
    fallback_error: str | None = None

    if classifier is not None:
        cat, conf = classifier.predict(text)
        source = "multilingual_classifier"
        should_try_llm = conf < threshold
    else:
        cat, conf = "", 0.0
        source = "llm"
        should_try_llm = True

    if should_try_llm:
        llm_client = llm or LLMAdapter()
        try:
            result = llm_client.classify_with_provenance(text, en_text)
            cat, conf = result.category, result.confidence
            source = f"llm:{result.provider}"
        except LLMProviderError as exc:
            cat, conf = LLMAdapter.rule_fallback(f"{text} {en_text}")
            source = "rule_fallback"
            fallback_error = type(exc).__name__

    audit_entry = {
        "node": "classify",
        "source": source,
        "category": cat,
        "confidence": round(conf, 4),
    }
    if fallback_error:
        audit_entry["provider_error"] = fallback_error
    audit.append(audit_entry)
    return {
        **state,
        "category": cat,
        "category_confidence": conf,
        "classification_source": source,
        "audit_log": audit,
    }
