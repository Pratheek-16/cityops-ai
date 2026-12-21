"""Language detection for en, te, hi, and code-mixed Latin-script complaints."""

import re

from services.common.config import get_settings
from services.common.schemas import LanguageCode

_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")

# High-signal transliterated Telugu & Hindi tokens in Latin script
_MIXED_MARKERS = {
    "meeda", "neellu", "aagipoyayi", "daggara", "pagilindi", "chetta", "dabba",
    "cheyatledu", "vasthundi", "vasthunnayi", "tegi", "padindi", "undi", "ayyindi",
    "pampandi", "lo", "nundi", "bayata", "chala", "cheyi",
    "paani", "sadak", "gadda", "kachra", "bijli", "taar", "kharab", "bandh",
    "bahut", "jaldi", "karo", "nahi", "hai", "mein", "pe", "ki", "ka",
}


def detect_language(text: str, hint: LanguageCode | None = None) -> LanguageCode:
    """Detect complaint language among configured supported languages."""
    supported = set(get_settings().language_list)

    if _TELUGU_RE.search(text):
        return LanguageCode.TE if "te" in supported else LanguageCode.UNKNOWN
    if _DEVANAGARI_RE.search(text):
        return LanguageCode.HI if "hi" in supported else LanguageCode.UNKNOWN

    tokens = set(re.findall(r"[a-zA-Z]+", text.lower()))
    if len(tokens & _MIXED_MARKERS) >= 2 and "mixed" in supported:
        return LanguageCode.MIXED

    if hint and hint.value in supported and hint != LanguageCode.UNKNOWN:
        return hint

    if tokens and "en" in supported:
        return LanguageCode.EN

    return LanguageCode.UNKNOWN
