"""Build a clinician-review summary from interview answers only."""

from __future__ import annotations

from app.services.interview import FIELD_LABELS, QUESTIONS, InterviewState, missing_fields

NOTICE = (
    "This summary was compiled from the interview answers for review by a clinician. "
    "It is not a diagnosis, a prescription, or a treatment plan."
)


def build_summary(state: InterviewState, profile: dict, safety: dict) -> dict:
    answers = state.answers
    missing = missing_fields(state)
    questions = []
    if state.unknown:
        questions.append("The patient marked some items as unknown: " + ", ".join(FIELD_LABELS[item] for item in state.unknown) + ".")
    if missing:
        questions.append("Please confirm the items that are still missing.")
    questions.append("Please review the reported symptoms, history, medicines, and allergies with the patient.")
    return {
        "notice": NOTICE,
        "chief_complaint": answers.get("chief_complaint") or "Not provided",
        "symptoms": answers.get("chief_complaint") or "Not provided",
        "onset_and_duration": answers.get("symptom_duration") or "Not provided",
        "location": answers.get("symptom_location") or "Not provided",
        "severity": answers.get("severity") or "Not provided",
        "frequency": answers.get("frequency") or "Not provided",
        "associated_symptoms": answers.get("associated_symptoms") or "Not provided",
        "previous_occurrences": answers.get("previous_occurrences") or "Not provided",
        "medical_history": answers.get("medical_history") or profile.get("medical_history") or "Not provided",
        "medications": answers.get("medications") or profile.get("medications") or "Not provided",
        "allergies": answers.get("allergies") or profile.get("allergies") or "Not provided",
        "age": profile.get("age"),
        "sex": profile.get("sex"),
        "safety_screening": safety,
        "information_still_missing": missing,
        "questions_for_the_doctor": questions,
        "retrieved_evidence": state.sources,
        "retrieval_notice": state.retrieval_notice,
        "model_note": state.model_note,
        "fields": [key for key, _ in QUESTIONS],
    }
