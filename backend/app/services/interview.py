"""Structured consultation interview. Questions come from missing fields, not from a diagnosis."""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, ValidationError

QUESTIONS: list[tuple[str, str]] = [
    ("chief_complaint", "What health issue would you like to describe?"),
    ("symptom_duration", "How long has this been going on?"),
    ("symptom_location", "Where do you feel it?"),
    ("severity", "How severe is it, in your own words?"),
    ("frequency", "How often does it happen?"),
    ("associated_symptoms", "Are there any other symptoms along with it?"),
    ("previous_occurrences", "Has this happened before?"),
    ("medical_history", "Is there medical history a clinician should know about?"),
    ("medications", "Are you taking any medicines now?"),
    ("allergies", "Do you have any known allergies?"),
]

FIELD_LABELS = {key: key.replace("_", " ") for key, _ in QUESTIONS}
UNKNOWN_RE = re.compile(r"^\s*(i\s+do\s*n[o']?t\s+know|dont know|not sure|unknown|no idea|skip)\s*[.!]?\s*$", re.I)
CORRECTION_RE = re.compile(
    r"\b(correction|actually|change|update)\b.*\b(complaint|duration|location|severity|frequency|associated|previous|history|medicine|medication|allerg)",
    re.I,
)
CORRECTION_FIELDS = [
    (re.compile(r"\b(complaint|health issue)\b", re.I), "chief_complaint"),
    (re.compile(r"\bduration|how long\b", re.I), "symptom_duration"),
    (re.compile(r"\blocation|where\b", re.I), "symptom_location"),
    (re.compile(r"\bseverity|severe\b", re.I), "severity"),
    (re.compile(r"\bfrequency|how often\b", re.I), "frequency"),
    (re.compile(r"\bassociated|other symptoms\b", re.I), "associated_symptoms"),
    (re.compile(r"\bprevious|before\b", re.I), "previous_occurrences"),
    (re.compile(r"\bhistory\b", re.I), "medical_history"),
    (re.compile(r"\bmedicine|medication\b", re.I), "medications"),
    (re.compile(r"\ballerg", re.I), "allergies"),
]


class AnswerExtraction(BaseModel):
    field: str
    value: str = ""
    unknown: bool = False


class InterviewState(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)
    unknown: list[str] = Field(default_factory=list)
    asked: list[str] = Field(default_factory=list)
    current_field: str | None = "chief_complaint"
    sources: list[dict] = Field(default_factory=list)
    retrieval_notice: str | None = None
    model_note: str | None = None


def question_for(field: str, profile: dict | None = None) -> str:
    base = dict(QUESTIONS)[field]
    if not profile:
        return base
    saved = {
        "medical_history": profile.get("medical_history"),
        "medications": profile.get("medications"),
        "allergies": profile.get("allergies"),
    }.get(field)
    if saved:
        return f"Your synthetic profile lists {FIELD_LABELS[field]} as: {saved}. Is that still correct? If not, type the update."
    return base


def next_field(state: InterviewState) -> str | None:
    done = set(state.answers) | set(state.unknown)
    for key, _ in QUESTIONS:
        if key not in done:
            return key
    return None


def missing_fields(state: InterviewState) -> list[str]:
    missing = [FIELD_LABELS[key] for key, _ in QUESTIONS if key not in state.answers]
    return missing


def is_unknown(text: str) -> bool:
    return UNKNOWN_RE.search(text or "") is not None


def correction_field(text: str) -> str | None:
    if not CORRECTION_RE.search(text or ""):
        return None
    for pattern, field in CORRECTION_FIELDS:
        if pattern.search(text):
            return field
    return None


def apply_answer(state: InterviewState, field: str, value: str, unknown: bool = False) -> None:
    if unknown:
        state.answers.pop(field, None)
        if field not in state.unknown:
            state.unknown.append(field)
    else:
        cleaned = " ".join((value or "").split())
        state.answers[field] = cleaned
        if field in state.unknown:
            state.unknown.remove(field)
    if field not in state.asked:
        state.asked.append(field)


def parse_extraction(raw: str, expected_field: str) -> AnswerExtraction | None:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).removesuffix("```").strip()
    try:
        payload = json.loads(text)
        parsed = AnswerExtraction.model_validate(payload)
    except (json.JSONDecodeError, ValidationError, TypeError):
        return None
    if parsed.field != expected_field:
        return None
    if re.search(r"\b(diagnos\w*|prescrib\w*|you have)\b", parsed.value, re.I):
        return None
    return parsed


def extraction_messages(field: str, question: str, answer: str) -> list[dict]:
    return [
        {
            "role": "system",
            "content": (
                "Extract the patient's answer for one interview field. "
                "Return JSON only with keys field, value, and unknown. "
                "Do not diagnose, do not name a disease the person has, and do not suggest a medicine or dose. "
                "If the patient says they do not know, set unknown to true and value to an empty string. "
                "Copy the patient's meaning. Do not add symptoms they did not mention."
            ),
        },
        {
            "role": "user",
            "content": json.dumps({"field": field, "question": question, "answer": answer}),
        },
    ]
