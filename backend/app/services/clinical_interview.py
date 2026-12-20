"""Hosted-model clinical interview and summary prompts. No diagnosis or prescribing."""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, ValidationError

INTERVIEW_PROMPT_VERSION = "clinical-interview-v5"
SUMMARY_PROMPT_VERSION = "clinical-summary-v3"
MISSING = "Not provided"

OPENING = {
    "en": (
        "This demonstration interview collects what you report so a doctor can review it. "
        "It is not a diagnosis, not a prescription, and not a substitute for professional medical care. "
        "Use synthetic details only. What health concern would you like to describe?"
    ),
    "ta": (
        "இந்த செயல்விளக்க நேர்காணல், நீங்கள் சொல்வதை மருத்துவர் பார்ப்பதற்காக சேகரிக்கிறது. "
        "இது நோயறிதல் அல்ல, மருந்து பரிந்துரை அல்ல, தொழில்முறை மருத்துவ பரிசோதனைக்கு மாற்றும் அல்ல. "
        "செயற்கை விவரங்களை மட்டும் பயன்படுத்தவும். உங்கள் உடல்நலக் கவலையைச் சொல்லுங்கள்."
    ),
}
OPENING["auto"] = OPENING["en"] + " " + OPENING["ta"]

UNAVAILABLE = {
    "en": "The hosted language model is unavailable, so the next interview question was not generated. Your message was saved.",
    "ta": "ஹோஸ்ட் செய்யப்பட்ட மொழி மாதிரி கிடைக்கவில்லை. அடுத்த கேள்வி உருவாக்கப்படவில்லை. உங்கள் செய்தி சேமிக்கப்பட்டது.",
}


class InterviewTurn(BaseModel):
    next_question: str = Field(min_length=1, max_length=500)
    interview_ready_to_finish: bool = False
    clarification_needed: bool = False


class SummaryDraft(BaseModel):
    chief_complaint: str
    history_of_present_illness: str
    symptoms_reported: str
    symptom_onset: str
    duration: str
    frequency: str
    severity: str
    progression: str
    associated_symptoms: str
    aggravating_factors: str
    relieving_factors: str
    relevant_medical_history: str
    reported_medication_history: str
    reported_allergies: str
    safety_screening_results: str
    important_patient_statements: str
    missing_information: str
    items_requiring_clarification: str
    overall_discussion_summary: str


SUMMARY_FIELDS = list(SummaryDraft.model_fields)


def parse_json_object(raw: str) -> dict | None:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).removesuffix("```").strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return payload if isinstance(payload, dict) else None


TOPIC_GROUPS = (
    ("location", "where", "இடம்", "எங்கு", "பகுதி"),
    ("severity", "severe", "தீவிர", "out of 10", "1 முதல் 10", "1-10"),
    ("quality", "throbbing", "எவ்வாறு உணர", "nature of"),
    ("associated", "other symptom", "பிற அறிகுறி", "together with"),
)


def asks_multiple_topics(question: str) -> bool:
    lowered = question.lower()
    hits = sum(1 for group in TOPIC_GROUPS if any(marker in lowered for marker in group))
    return hits >= 2


def parse_interview_turn(raw: str) -> InterviewTurn | None:
    payload = parse_json_object(raw)
    if payload is None:
        return None
    try:
        turn = InterviewTurn.model_validate(payload)
    except ValidationError:
        return None
    if re.search(r"\b(diagnos\w*|prescrib\w*|take this medicine)\b", turn.next_question, re.I):
        return None
    if re.search(r"\byou have (a |an )?(migraine|infection|disease|diabetes|condition)\b", turn.next_question, re.I):
        return None
    visible = re.sub(r"\([^)]*\)", "", turn.next_question)
    if visible.count("?") + visible.count("？") > 1:
        return None
    if asks_multiple_topics(turn.next_question):
        return None
    return turn


def _summary_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, list):
        parts = [_summary_text(item) for item in value]
        return "; ".join(part for part in parts if part)
    if isinstance(value, dict):
        parts = [_summary_text(item) for item in value.values()]
        return "; ".join(part for part in parts if part)
    return str(value)


def parse_summary(raw: str) -> SummaryDraft | None:
    draft, _category = parse_summary_result(raw)
    return draft


def parse_summary_result(raw: str) -> tuple[SummaryDraft | None, str | None]:
    payload = parse_json_object(raw)
    if payload is None:
        return None, "response_parsing"
    aliases = {
        "onset": "symptom_onset",
        "reported_medical_history": "relevant_medical_history",
        "reported_medications": "reported_medication_history",
        "safety_screening": "safety_screening_results",
        "items_requiring_doctor_clarification": "items_requiring_clarification",
        "consultation_discussion_summary": "overall_discussion_summary",
    }
    for source, target in aliases.items():
        if target not in payload and payload.get(source):
            payload[target] = payload.get(source)
    if "symptom_onset" not in payload and payload.get("onset_and_duration"):
        payload["symptom_onset"] = payload.get("onset_and_duration")
        payload.setdefault("duration", payload.get("onset_and_duration"))
    if "missing_information" not in payload and payload.get("information_not_collected"):
        payload["missing_information"] = payload.get("information_not_collected")
    for field in SUMMARY_FIELDS:
        if field in payload:
            payload[field] = _summary_text(payload.get(field))
    if not str(payload.get("chief_complaint") or "").strip():
        return None, "validation"
    if not str(payload.get("overall_discussion_summary") or "").strip():
        return None, "validation"
    for field in SUMMARY_FIELDS:
        payload.setdefault(field, MISSING)
    try:
        draft = SummaryDraft.model_validate(payload)
    except ValidationError:
        return None, "validation"
    cleaned = {}
    for field in SUMMARY_FIELDS:
        value = " ".join(str(getattr(draft, field) or "").split())
        cleaned[field] = value or MISSING
    text = " ".join(cleaned.values())
    if re.search(r"\b(diagnosis is|prescribe|take \d+\s*mg)\b", text, re.I):
        return None, "validation"
    return SummaryDraft.model_validate(cleaned), None


TOPIC_EVIDENCE = {
    "location": (
        r"\b(right|left|front|back|side|forehead|temple|behind|around the|located)\b",
        r"(வலது|இடது|முன்|பின்|பக்கம்|நெற்றி|இடம்|எங்கே)",
    ),
    "duration": (
        r"\b(\d+|one|two|three|four|five|six|seven|few|several|couple)\s+(day|days|week|weeks|month|months|hour|hours)\b",
        r"\b(since yesterday|since today|for the past|past couple)\b",
        r"(\d+|ஒரு|இரண்டு|மூன்று|நான்கு|ஐந்து)\s*(நாள்|நாட்கள்|வாரம்|மாதம்)",
        r"(நேற்று முதல்|இன்று முதல்|நாட்களாக)",
    ),
    "onset": (r"\b(started|began|onset)\b", r"(தொடங்கியது|ஆரம்பித்தது|தொடங்கி)"),
    "severity": (r"\b(\d+\s*(out of|/)\s*10|severe|mild|moderate|severity)\b", r"(தீவிர|லேசான|மிதமான|அதிகமாக)"),
    "frequency": (
        r"\b(comes and goes|come and go|intermittent|constant|every day|daily|during the day|how often)\b",
        r"(அடிக்கடி|வந்து போகும்|எப்போதும்|தினமும்)",
    ),
    "progression": (r"\b(worse|better|more severe|started mildly|stronger than|becoming)\b", r"(மோசமாக|குறைந்தது|அதிகரித்தது)"),
    "associated": (
        r"\b(nausea|nauseous|vomit|bright light|fever|dizzy|uncomfortable when)\b",
        r"(காய்ச்சல்|இருமல்|வாந்தி|மயக்கம்|தலைவலி)",
    ),
    "medications": (r"\b(medicine|medication|tablet|drug|not taken any|marunthu|maathirai)\b", r"(மருந்து|மாத்திரை)"),
    "history": (r"\b(medical conditions?|medical history|no major|diabetes|asthma)\b", r"(மருத்துவ வரலாறு|சர்க்கரை|ஆஸ்துமா|நோய்)"),
    "allergies": (r"\ballerg", r"ஒவ்வாமை"),
    "triggers": (r"\b(trigger|bright light|not sure if anything)\b", r"(அதிகமாகும்|வெளிச்சம்)"),
    "relieving": (r"\b(makes it better|reliev|helps the|rest helps)\b", r"(குறையும்|ஓய்வு)"),
    "previous": (r"\b(before|previous|than usual|happened before|in the past|past headaches?)\b", r"(முன்பு|முன்னர்)"),
}

QUESTION_TOPICS = {
    "allergies": ("allerg", "ஒவ்வாமை"),
    "relieving": ("relieve", "make it better", "makes it better", "helps", "குறையுமா", "குறையும்"),
    "duration": ("how long", "duration", "episode", "when did this start", "how many days", "எவ்வளவு நாள்", "எத்தனை நாள்", "நாட்களாக"),
    "location": ("where", "located", "location", "which side", "எங்கே", "எந்த இடம்"),
    "onset": ("when did", "onset", "எப்போது தொடங்க"),
    "severity": ("severe", "severity", "out of 10", "scale of", "தீவிர", "எவ்வளவு அதிகம்"),
    "frequency": ("how often", "frequency", "come and go", "comes and goes", "அடிக்கடி"),
    "progression": ("getting worse", "getting better", "progression", "changed", "மோசமாக", "அதிகரி"),
    "associated": ("other symptom", "along with", "anything else besides", "வேறு அறிகுறி"),
    "medications": ("medicine", "medication", "tablet", "மருந்து", "மாத்திரை"),
    "history": ("medical history", "medical condition", "ongoing condition", "மருத்துவ வரலாறு"),
    "triggers": ("trigger", "worse when", "bring it on", "அதிகமாக"),
    "previous": ("happened before", "previous episode", "முன்பு"),
}

MISSING_QUESTIONS = (
    ("allergies", "Do you have any known allergies?"),
    ("relieving", "Does anything make it better?"),
    ("history", "Is there any other medical history you want the doctor to know about?"),
    ("medications", "Have you taken any medicine for this?"),
    ("previous", "Has this happened before?"),
    ("associated", "Are there any other symptoms you have not mentioned yet?"),
    ("triggers", "Have you noticed anything that makes it worse?"),
    ("frequency", "How often does it happen?"),
    ("severity", "How severe is it right now?"),
    ("location", "Where do you feel it?"),
    ("duration", "How long has this been going on?"),
)

MISSING_QUESTIONS_TA = (
    ("allergies", "உங்களுக்கு ஏதேனும் ஒவ்வாமை இருக்கிறதா?"),
    ("relieving", "எதனாவது இது குறையுமா?"),
    ("history", "மருத்துவர் தெரிந்துகொள்ள வேண்டிய வேறு உடல்நல விவரம் இருக்கிறதா?"),
    ("medications", "இதற்கு ஏதேனும் மருந்து எடுத்துக்கொண்டீர்களா?"),
    ("previous", "இது முன்பு வந்திருக்கிறதா?"),
    ("associated", "நீங்கள் இன்னும் சொல்லாத வேறு அறிகுறி இருக்கிறதா?"),
    ("triggers", "எதனால் இது அதிகமாகிறதென்று கவனித்தீர்களா?"),
    ("frequency", "இது எவ்வளவு அடிக்கடி வருகிறது?"),
    ("severity", "இப்போது இது எவ்வளவு அதிகமாக இருக்கிறது?"),
    ("location", "இது எங்கே இருக்கிறது?"),
    ("duration", "இது எவ்வளவு நாட்களாக இருக்கிறது?"),
)

CLOSING_QUESTION = "Is there anything else you want the doctor to know before we finish?"
CLOSING_QUESTION_TA = "முடிப்பதற்கு முன் மருத்துவரிடம் சொல்ல வேண்டியது வேறு ஏதாவது இருக்கிறதா?"
FINISH_PROMPT = "Thank you. You can end the consultation when you are ready."
FINISH_PROMPT_TA = "நன்றி. நீங்கள் தயாராக இருக்கும்போது இந்த ஆலோசனையை முடிக்கலாம்."
DONE_RE = re.compile(
    r"^\s*(no[\s,.]*)?(that'?s it|that is it|nothing else|no more|i'?m done|that is all|that'?s all|finished|finish)(\s+from my side)?[\s.]*$",
    re.I,
)
DONE_TAIL_RE = re.compile(
    r"(that'?s it|that is it|nothing else(?: to add)?|i'?m done|i am done|that is all(?: i can remember)?|that'?s all(?: i can remember)?|i have nothing else)(?:\s+for now)?(?:\s+from my side)?[\s.]*$",
    re.I,
)
DONE_TA_RE = re.compile(
    r"(அவ்வளவுதான்|அவ்வளவு தான்|வேற(?:ு)? ஒன்(?:னு|று)ம் இல்லை|வேறு எதுவும் இல்லை|போதும்|இவ்வளவுதான் நினைவில்|அதெல்லாம் தான்)",
)
NO_RE = re.compile(r"^\s*no[\s.]*$", re.I)
NO_TA_RE = re.compile(r"^\s*(இல்லை|இல்ல)[\s.]*$")


def missing_questions(language: str = "en") -> tuple[tuple[str, str], ...]:
    return MISSING_QUESTIONS_TA if language == "ta" else MISSING_QUESTIONS


def closing_question(language: str = "en") -> str:
    return CLOSING_QUESTION_TA if language == "ta" else CLOSING_QUESTION


def finish_prompt(language: str = "en") -> str:
    return FINISH_PROMPT_TA if language == "ta" else FINISH_PROMPT


def patient_text(transcript: list[tuple[str, str]]) -> str:
    return " ".join(content for role, content in transcript if role == "user")


def covered_topics(transcript: list[tuple[str, str]]) -> set[str]:
    text = patient_text(transcript).lower()
    found = set()
    for topic, patterns in TOPIC_EVIDENCE.items():
        if any(re.search(pattern, text) for pattern in patterns):
            found.add(topic)
    return found


def question_topic(question: str) -> str | None:
    lowered = question.lower()
    for topic, markers in QUESTION_TOPICS.items():
        if any(marker in lowered for marker in markers):
            return topic
    return None


def question_repeats_covered_topic(question: str, transcript: list[tuple[str, str]]) -> bool:
    topic = question_topic(question)
    return bool(topic and topic in covered_topics(transcript))


def is_closing_question(question: str) -> bool:
    text = question or ""
    lowered = text.lower()
    return (
        "anything else you want the doctor to know" in lowered
        or "மருத்துவரிடம் சொல்ல" in text
        or "வேறு ஏதாவது இருக்கிறதா" in text
    )


def patient_done(text: str, previous_question: str | None = None) -> bool:
    cleaned = " ".join((text or "").split())
    if DONE_RE.search(cleaned) or DONE_TAIL_RE.search(cleaned) or DONE_TA_RE.search(cleaned):
        return True
    if not previous_question or not is_closing_question(previous_question):
        return False
    return bool(NO_RE.search(cleaned) or NO_TA_RE.search(cleaned))


def asked_topics(asked: list[str]) -> set[str]:
    return {topic for topic in (question_topic(item) for item in asked) if topic}


def fallback_interview_turn(
    transcript: list[tuple[str, str]],
    asked: list[str],
    language: str = "en",
) -> InterviewTurn:
    covered = covered_topics(transcript) | asked_topics(asked)
    asked_lower = {item.strip().lower() for item in asked}
    questions = missing_questions(language)
    if any(is_closing_question(item) for item in asked):
        return InterviewTurn(next_question=finish_prompt(language), interview_ready_to_finish=True)
    for topic, question in questions:
        if topic not in covered and question.lower() not in asked_lower:
            return InterviewTurn(next_question=question, interview_ready_to_finish=False)
    return InterviewTurn(next_question=closing_question(language), interview_ready_to_finish=True)


def interview_messages(
    language: str,
    transcript: list[tuple[str, str]],
    retry: bool = False,
    context: dict | None = None,
) -> list[dict]:
    lines = [f"{role}: {content}" for role, content in transcript]
    covered = sorted(covered_topics(transcript))
    missing = [topic for topic, _question in missing_questions(language) if topic not in covered]
    retry_note = (
        " The previous reply was not usable. If the patient corrected an earlier answer, accept the correction. Ask exactly one short question about a different unanswered topic."
        if retry
        else ""
    )
    context = context or {}
    if language == "ta":
        language_instruction = (
            "Reply in natural conversational Tamil suitable for speaking aloud. "
            "Avoid literary Tamil and complex medical words unless needed. "
            "If a medical term is needed, explain it in simple Tamil. "
            "Do not use English unless the patient used English or a medical term needs it. "
            "Do not translate the patient's words incorrectly. Preserve the meaning of what the patient said. "
            "If the patient mixed Tamil and English, keep the reply in natural spoken Tamil and keep familiar English words the patient used."
        )
    else:
        language_instruction = "Reply in simple, clear, patient-friendly English."
    return [
        {
            "role": "system",
            "content": (
                "You conduct a demonstration clinical interview. You are not a doctor. "
                "Do not diagnose, do not name a disease the person has, do not explain a cause, and do not recommend a medicine or dose. "
                "Read the whole transcript, including long answers that already cover several topics. "
                "Ask one relevant follow-up question at a time. The question must cover only one topic. "
                "Do not combine several questions in one sentence. "
                "Do not ask again about a topic the patient already answered, even if the earlier question used different words. "
                "If the patient already described location, duration, severity, frequency, progression, associated symptoms, medicines, or history, treat those topics as answered. "
                "If the patient says that is all they can remember, or that they have nothing else to add, do not ask another interview question. "
                "Ask only about a topic that is still missing or unclear. "
                "If the patient asks what is causing the problem, do not suggest a cause. Ask about a missing topic or whether they have anything else to add. "
                "If the meaning is unclear, ask for clarification instead of guessing. "
                "Allow corrections and unknown answers such as I don't know. "
                "Do not invent symptoms, history, medicines, or allergies. "
                f"{language_instruction} "
                "Return JSON only with keys next_question, interview_ready_to_finish, and clarification_needed. "
                f"Consultation ID: {context.get('consultation_id') or 'unknown'}. "
                f"Detected language: {context.get('detected_language') or language}. "
                f"Preferred consultation language: {context.get('preferred_language') or language}. "
                f"Previous language: {context.get('previous_language') or 'none'}. "
                f"Language switch: {bool(context.get('language_switch'))}. "
                f"Interview stage: {context.get('interview_stage') or 'follow_up'}. "
                f"Topics already covered: {', '.join(covered) or 'none'}. "
                f"Topics still missing: {', '.join(missing) or 'none'}. "
                f"Prompt version {INTERVIEW_PROMPT_VERSION}.{retry_note}"
            ),
        },
        {"role": "user", "content": "Transcript so far:\n" + "\n".join(lines)},
    ]


def summary_messages(
    transcript: list[tuple[str, str]],
    safety_note: str,
    language: str = "en",
    correction: bool = False,
    consultation_language: str | None = None,
    summary_language: str = "en",
) -> list[dict]:
    lines = [f"{role}: {content}" for role, content in transcript]
    fields = ", ".join(SUMMARY_FIELDS)
    correction_note = (
        " The previous reply was not valid summary JSON. Return only one JSON object with every required key."
        if correction
        else ""
    )
    spoken = consultation_language or language or "en"
    output_language = summary_language or "en"
    language_note = (
        "The transcript may contain English, Tamil script, or mixed Tamil-English speech. "
        "Interpret Tamil and Tanglish accurately. Do not drop clinically meaningful patient statements. "
        f"Write every summary field in {'English' if output_language == 'en' else output_language}. "
        "Keep the patient's original words in important_patient_statements where they matter. "
        if spoken != "en" or output_language == "en"
        else "Write the field values in English, and keep the patient's original words where they matter. "
    )
    return [
        {
            "role": "system",
            "content": (
                "Write a doctor-facing clinical review summary from the transcript only. "
                "Return JSON only with these keys: "
                f"{fields}. "
                "Every field value must be a single string, not a list or object. "
                f"{language_note}"
                "Treat every clinical statement as patient-reported, not as a confirmed finding. "
                "If a topic was not discussed, set that field to exactly Not provided. "
                "Use Requires clarification when the transcript is incomplete or contradictory. "
                "Keep each field to one or two short sentences so the JSON is complete. "
                "Do not infer missing history, medicines, allergies, or symptoms. "
                "Do not diagnose and do not recommend treatment. "
                "safety_screening_results must use the supplied safety note. "
                "This draft is not a doctor-approved record. "
                f"Consultation language: {spoken}. Summary language: {output_language}. "
                f"Prompt version {SUMMARY_PROMPT_VERSION}.{correction_note}"
            ),
        },
        {"role": "user", "content": f"Safety note: {safety_note}\n\nTranscript:\n" + "\n".join(lines)},
    ]


def guard_unmentioned(draft: SummaryDraft, transcript_text: str) -> SummaryDraft:
    lowered = transcript_text.lower()
    data = draft.model_dump()
    checks = {
        "reported_medication_history": ("medicine", "medication", "tablet", "மருந்து", "மாத்திரை", "marunthu", "maathirai"),
        "reported_allergies": ("allerg", "ஒவ்வாமை", "ovvamai"),
        "relevant_medical_history": ("history", "diabetes", "pressure", "asthma", "condition", "நோய்", "சர்க்கரை", "neerizhivu"),
    }
    for field, needles in checks.items():
        if not any(needle in lowered for needle in needles):
            data[field] = MISSING
    return SummaryDraft.model_validate(data)
