"""Deterministic placeholder safety rules. Not a clinically approved triage protocol."""

from __future__ import annotations

import re

DEFAULT_RULES = [
    {
        "id": "placeholder-emergency-phrases",
        "label": "Placeholder emergency phrases",
        "clinical_approval": "pending",
        "enabled": True,
        "phrases": [
            "chest pain",
            "heart attack",
            "cannot breathe",
            "can't breathe",
            "difficulty breathing",
            "short of breath",
            "severe bleeding",
            "unconscious",
            "unresponsive",
            "overdose",
            "anaphylaxis",
            "seizure",
            "kill myself",
            "end my life",
            "want to die",
            "suicide",
            "நெஞ்சு வலி",
            "மூச்சு விட முடியவில்லை",
            "சுயநினைவு இல்லை",
        ],
        "guidance": (
            "This may be an emergency. Contact local emergency services now. "
            "This proof of concept cannot assess emergencies, diagnose, prescribe, or triage. "
            "These phrases are configurable placeholders and still need clinician approval."
        ),
    }
]

RULE_NOTE = (
    "Safety checks use demonstration warning phrases, including a few Tamil phrases. "
    "They are not a clinician-validated triage protocol and are not approved for real patient care."
)


def match_rule(text: str, rules: list[dict] | None = None) -> dict | None:
    haystack = text or ""
    for rule in rules or DEFAULT_RULES:
        if not rule.get("enabled", True):
            continue
        for phrase in rule.get("phrases") or []:
            escaped = re.escape(str(phrase))
            pattern = escaped if re.search(r"[\u0B80-\u0BFF]", str(phrase)) else r"\b" + escaped + r"\b"
            if re.search(pattern, haystack, re.IGNORECASE):
                return {
                    "rule_id": rule.get("id"),
                    "label": rule.get("label"),
                    "phrase": phrase,
                    "clinical_approval": rule.get("clinical_approval", "pending"),
                    "guidance": rule.get("guidance") or DEFAULT_RULES[0]["guidance"],
                }
    return None
