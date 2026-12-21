"""Workflow node 1: classify using small multilingual classifier with LLM fallback."""

from typing import Any

from models.classifier import MultilingualClassifier
from services.common.config import get_settings
from services.common.llm import LLMAdapter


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

    if classifier is not None:
        cat, conf = classifier.predict(text)
        source = "multilingual_classifier"
        if conf < threshold:
            llm_client = llm or LLMAdapter()
            cat, conf = llm_client.classify_complaint(text, en_text)
            source = "llm_fallback"
    else:
        llm_client = llm or LLMAdapter()
        cat, conf = llm_client.classify_complaint(text, en_text)
        source = "llm_baseline"

    audit.append({"node": "classify", "source": source, "category": cat, "confidence": round(conf, 4)})
    return {
        **state,
        "category": cat,
        "category_confidence": conf,
        "audit_log": audit,
    }
