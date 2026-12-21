"""PII masking utility applied before any LLM or external call."""

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?91[-\s]?)?\b[6-9]\d{9}\b|\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}[-\s]?\d{4}[-\s]?\d{4}\b")
_NAME_PATTERNS = [
    re.compile(r"(?i)\b(?:my name is|i am|this is)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)"),
    re.compile(r"(?:నా పేరు|మేరా నామ్|मेरा नाम)\s+([^\s,।.]+(?:\s+[^\s,।.]+)?)"),
]


def mask_pii(text: str) -> str:
    """Mask emails, phone numbers, 12-digit IDs, and self-reported names."""
    masked = _EMAIL_RE.sub("[EMAIL]", text)
    masked = _AADHAAR_RE.sub("[ID]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    for pat in _NAME_PATTERNS:
        masked = pat.sub(lambda m: m.group(0).replace(m.group(1), "[NAME]"), masked)
    return masked
