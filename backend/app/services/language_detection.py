"""Consultation language detection for English, Tamil, and Tanglish.

Provider metadata is used first when it is reliable. Script and conversational
markers are a fallback. A single ambiguous word does not change the preferred
language. Confidence is returned only when the provider supplied it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SUPPORTED_LANGUAGES = ("en", "ta")
DEFAULT_LANGUAGE = "en"

PROVIDER_LANGUAGE_ALIASES = {
    "en": "en",
    "eng": "en",
    "english": "en",
    "ta": "ta",
    "tam": "ta",
    "tamil": "ta",
}

TAMIL_SCRIPT_RE = re.compile(r"[\u0B80-\u0BFF]")
LATIN_RE = re.compile(r"[A-Za-z]")
TOKEN_RE = re.compile(r"[A-Za-z\u0B80-\u0BFF']+")

# Conversational Tamil written in Latin script. Short particles such as "ah"
# and "um" are ignored because they also appear in English speech.
TANGLISH_MARKERS = {
    "enakku",
    "enaku",
    "enakke",
    "naan",
    "nan",
    "naanga",
    "irukku",
    "iruku",
    "irukkirathu",
    "irukkiren",
    "irukken",
    "romba",
    "rombha",
    "konjam",
    "nalla",
    "vali",
    "kaichal",
    "kaichchal",
    "kaachal",
    "irumal",
    "irummal",
    "thalai",
    "thalaivali",
    "udambu",
    "udal",
    "marunthu",
    "marundu",
    "maathirai",
    "mathirai",
    "ungalukku",
    "ungaluku",
    "eppo",
    "eppozhuthu",
    "innaiku",
    "inniku",
    "nethu",
    "netru",
    "mudiyala",
    "mudiyathu",
    "vendum",
    "venum",
    "saapadu",
    "sapadu",
    "thookam",
    "tookam",
    "nesam",
    "nesama",
}

AMBIGUOUS_SHORT = {
    "yes",
    "no",
    "ok",
    "okay",
    "hmm",
    "ha",
    "haan",
    "yeah",
    "yep",
    "nope",
    "fine",
    "thanks",
    "thank",
    "you",
    "seri",
    "sari",
    "illai",
    "illa",
    "aama",
    "aam",
    "ஆம்",
    "ஆமா",
    "இல்லை",
    "இல்ல",
    "சரி",
    "ம்",
    "ஓகே",
}


@dataclass(frozen=True)
class LanguageDecision:
    language_code: str
    preferred_language: str
    method: str
    confidence: float | None
    is_language_switch: bool
    mixed: bool
    previous_language: str | None


def normalize_language(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip().lower().replace("_", "-")
    if cleaned in PROVIDER_LANGUAGE_ALIASES:
        return PROVIDER_LANGUAGE_ALIASES[cleaned]
    prefix = cleaned.split("-", 1)[0]
    return PROVIDER_LANGUAGE_ALIASES.get(prefix)


def _tokens(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text or "")]


def _tamil_script_count(text: str) -> int:
    return len(TAMIL_SCRIPT_RE.findall(text or ""))


def _latin_count(text: str) -> int:
    return len(LATIN_RE.findall(text or ""))


def _tanglish_hits(tokens: list[str]) -> int:
    return sum(1 for token in tokens if token in TANGLISH_MARKERS)


def is_ambiguous_short(text: str) -> bool:
    tokens = _tokens(text)
    if not tokens:
        return True
    if len(tokens) == 1 and tokens[0] in AMBIGUOUS_SHORT:
        return True
    if len(tokens) <= 2 and all(token in AMBIGUOUS_SHORT for token in tokens):
        return True
    return False


def _provider_confidence(value: float | None) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)) and 0 <= float(value) <= 1:
        return float(value)
    return None


def detect_consultation_language(
    text: str,
    *,
    provider_language: str | None = None,
    provider_confidence: float | None = None,
    previous_language: str | None = None,
    preferred_language: str | None = None,
    default_language: str = DEFAULT_LANGUAGE,
) -> LanguageDecision:
    previous = normalize_language(previous_language) or normalize_language(preferred_language)
    preferred = normalize_language(preferred_language) or previous or normalize_language(default_language) or DEFAULT_LANGUAGE
    provider = normalize_language(provider_language)
    confidence = _provider_confidence(provider_confidence)
    tokens = _tokens(text)
    tamil_chars = _tamil_script_count(text)
    latin_chars = _latin_count(text)
    tanglish_hits = _tanglish_hits(tokens)
    mixed = bool(tamil_chars and latin_chars) or bool(tanglish_hits and latin_chars and not tamil_chars)

    if is_ambiguous_short(text) and previous:
        return LanguageDecision(
            language_code=previous,
            preferred_language=preferred,
            method="ambiguous_short",
            confidence=None,
            is_language_switch=False,
            mixed=False,
            previous_language=previous,
        )

    detected: str | None = None
    method = "fallback"

    if tamil_chars >= 2 and tamil_chars >= latin_chars:
        detected = "ta"
        method = "tamil_script"
        mixed = bool(latin_chars)
    elif tamil_chars >= 2 and latin_chars > tamil_chars:
        detected = "ta" if preferred == "ta" or tanglish_hits else "en"
        method = "mixed_script"
        mixed = True
    elif tanglish_hits >= 2 or (tanglish_hits >= 1 and len(tokens) >= 3):
        detected = "ta"
        method = "tanglish_markers"
        mixed = True
    elif provider in SUPPORTED_LANGUAGES:
        detected = provider
        method = "stt"
    elif latin_chars and not tamil_chars and tanglish_hits == 0:
        detected = "en"
        method = "latin_script"
    elif not latin_chars and not tamil_chars and previous:
        detected = previous
        method = "unsupported_script"
    elif previous:
        detected = previous
        method = "previous_language"
    else:
        detected = preferred
        method = "default"

    # A provider label of English is not enough to override clear Tanglish.
    if method == "stt" and provider == "en" and tanglish_hits >= 1 and len(tokens) >= 3:
        detected = "ta"
        method = "tanglish_markers"
        mixed = True

    if detected not in SUPPORTED_LANGUAGES:
        detected = preferred
        method = "default"
        confidence = None

    if method != "stt":
        confidence = None

    switched = bool(previous and detected != previous)
    next_preferred = detected
    if switched and is_ambiguous_short(text):
        next_preferred = preferred
        detected = preferred
        switched = False

    return LanguageDecision(
        language_code=detected,
        preferred_language=next_preferred,
        method=method,
        confidence=confidence,
        is_language_switch=switched,
        mixed=mixed,
        previous_language=previous,
    )


def language_status_label(
    *,
    preferred_language: str | None,
    detected_language: str | None,
    mixed: bool = False,
    has_patient_turn: bool = False,
    speaking: bool = False,
) -> str:
    if speaking:
        language = normalize_language(preferred_language) or DEFAULT_LANGUAGE
        return "AI responding in Tamil" if language == "ta" else "AI responding in English"
    if not has_patient_turn:
        return "Detecting language..."
    if mixed:
        return "Tamil-English mixed speech detected"
    language = normalize_language(detected_language) or normalize_language(preferred_language) or DEFAULT_LANGUAGE
    return "Tamil detected" if language == "ta" else "English detected"
