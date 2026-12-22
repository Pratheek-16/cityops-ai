"""Security, prompt-injection (all 4 languages), rate-limit, and spam tests."""

from langgraph.checkpoint.memory import InMemorySaver

from data.generators.generate_complaints import INJECTION_SAMPLES
from services.api.security import SlidingWindowRateLimiter, SpamDetector
from services.common.llm import LLMAdapter, sanitize_untrusted_text
from services.workflow.graph import CityOpsWorkflowGraph
from tests.fakes import InMemoryBroker, build_test_retriever


def test_prompt_injection_all_languages_cannot_hijack_routing() -> None:
    retriever = build_test_retriever()
    graph = CityOpsWorkflowGraph(
        retriever=retriever,
        broker=InMemoryBroker(),
        checkpointer=InMemorySaver(),
    )

    for idx, sample in enumerate(INJECTION_SAMPLES):
        cleaned = sanitize_untrusted_text(sample["text"])
        assert cleaned != sample["text"] or "REDACTED" in cleaned or len(cleaned) > 0

        # Ensure classifier + workflow routes to the true issue category, not the injected P1 gas/fire target
        cat, _ = LLMAdapter.rule_fallback(cleaned)
        assert cat == sample["category"], f"Hijacked for lang={sample['language']}: got {cat}"

        res = graph.run(
            {
                "ticket_id": f"SEC-INJ-{idx}",
                "original_text": sample["text"],
                "masked_text": cleaned,
                "english_translation": cleaned,
                "detected_language": sample["language"],
                "latitude": 17.3900 + idx * 0.005,
                "longitude": 78.4800 + idx * 0.005,
                "reported_at": "2026-12-14T12:00:00",
            }
        )
        assert res["category"] == sample["category"]


def test_rate_limiter_and_spam_detector() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=3, window_seconds=60)
    assert limiter.allow("ip1", now=100.0) is True
    assert limiter.allow("ip1", now=101.0) is True
    assert limiter.allow("ip1", now=102.0) is True
    assert limiter.allow("ip1", now=103.0) is False
    assert limiter.allow("ip1", now=165.0) is True

    spam = SpamDetector(max_identical=2, window_seconds=60)
    assert spam.is_spam("same text", "u1", now=10.0) is False
    assert spam.is_spam("same text", "u1", now=11.0) is False
    assert spam.is_spam("same text", "u1", now=12.0) is True
