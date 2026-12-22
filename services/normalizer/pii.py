"""PII masking utility applied before any LLM or external call."""

import re

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}[-\s]\d{4}[-\s]\d{4}\b|\b\d{12}\b")
_PHONE_RE = re.compile(
    r"(?:\+91[-\s]?)?[6-9]\d{4}[-\s]?\d{5}\b"  # Indian mobile (incl. +91 98765 43210)
    r"|\b0\d{2,4}[-\s]\d{3,4}[-\s]\d{4}\b"     # Indian landline (e.g. 040-2345-6789)
    r"|\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b"        # Standard 10-digit with separators
)
_NAME_PATTERNS = [
    # Case-insensitive trigger phrase, case-SENSITIVE capitalized name (avoids "This is urgent" / "I am worried")
    re.compile(
        r"\b(?:[Mm]y name is|[Ii] am|[Tt]his is)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b"
    ),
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
