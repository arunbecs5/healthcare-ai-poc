from app.services.clinical_interview import interview_messages, summary_messages
from app.services.language_detection import detect_consultation_language, is_ambiguous_short


def test_english_speech_is_detected():
    decision = detect_consultation_language("I have had a fever for three days and a dry cough.")
    assert decision.language_code == "en"
    assert decision.preferred_language == "en"
    assert decision.confidence is None
    assert decision.is_language_switch is False


def test_tamil_speech_is_detected_from_script():
    decision = detect_consultation_language("எனக்கு மூன்று நாட்களாக காய்ச்சல் இருக்கிறது. இருமலும் இருக்கிறது.")
    assert decision.language_code == "ta"
    assert decision.preferred_language == "ta"
    assert decision.method == "tamil_script"
    assert decision.confidence is None


def test_short_tamil_word_is_detected():
    decision = detect_consultation_language("காய்ச்சல்", previous_language="en", preferred_language="en")
    assert decision.language_code == "ta"
    assert decision.preferred_language == "ta"


def test_unsupported_script_does_not_become_english():
    decision = detect_consultation_language("کائی چل", provider_language="Urdu", previous_language="ta", preferred_language="ta")
    assert decision.preferred_language == "ta"
    assert decision.method in {"unsupported_script", "ambiguous_short", "previous_language"}


def test_tanglish_is_not_forced_to_english():
    decision = detect_consultation_language(
        "Enakku three days ah fever irukku, cough um irukku.",
        provider_language="en",
    )
    assert decision.language_code == "ta"
    assert decision.preferred_language == "ta"
    assert decision.mixed is True
    assert decision.method == "tanglish_markers"


def test_ambiguous_short_reply_does_not_switch_language():
    assert is_ambiguous_short("no")
    decision = detect_consultation_language("no", previous_language="ta", preferred_language="ta")
    assert decision.preferred_language == "ta"
    assert decision.is_language_switch is False
    assert decision.method == "ambiguous_short"


def test_language_switch_from_english_to_tamil():
    first = detect_consultation_language("I have a headache.", previous_language="en", preferred_language="en")
    second = detect_consultation_language(
        "வலி நேற்று இரவு முதல் அதிகமாக இருக்கிறது.",
        previous_language=first.preferred_language,
        preferred_language=first.preferred_language,
    )
    assert first.language_code == "en"
    assert second.language_code == "ta"
    assert second.preferred_language == "ta"
    assert second.is_language_switch is True


def test_language_switch_from_tamil_to_english():
    decision = detect_consultation_language(
        "The pain started last night and it is getting worse.",
        previous_language="ta",
        preferred_language="ta",
    )
    assert decision.language_code == "en"
    assert decision.preferred_language == "en"
    assert decision.is_language_switch is True


def test_provider_language_is_used_when_text_is_unclear():
    decision = detect_consultation_language("ம்ம்ம்", provider_language="tamil")
    assert decision.language_code == "ta"
    assert decision.method in {"stt", "ambiguous_short", "tamil_script"}


def test_missing_confidence_stays_null():
    decision = detect_consultation_language(
        "I have a cough.",
        provider_language="en",
        provider_confidence=None,
    )
    assert decision.confidence is None


def test_provider_confidence_is_kept_only_for_stt_method():
    decision = detect_consultation_language(
        "The cough is dry.",
        provider_language="english",
        provider_confidence=0.91,
    )
    assert decision.method == "stt"
    assert decision.confidence == 0.91


def test_tamil_interview_prompt_asks_for_spoken_tamil():
    messages = interview_messages("ta", [("user", "எனக்கு காய்ச்சல்")], context={"preferred_language": "ta"})
    system = messages[0]["content"]
    assert "conversational Tamil" in system
    assert "Reply in English." not in system


def test_summary_prompt_keeps_english_output_for_tamil_transcripts():
    messages = summary_messages(
        [("user", "எனக்கு மூன்று நாட்களாக காய்ச்சல் இருக்கிறது.")],
        "No warning phrase matched.",
        consultation_language="ta",
        summary_language="en",
    )
    system = messages[0]["content"]
    assert "Interpret Tamil and Tanglish accurately" in system
    assert "Write every summary field in English" in system
