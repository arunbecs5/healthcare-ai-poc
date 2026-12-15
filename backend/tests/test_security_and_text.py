import io
import wave

from cryptography.fernet import Fernet

from app.core.encryption import decrypt_secret, encrypt_secret, redact, secret_hint
from app.providers.audio_util import concat_wavs, split_for_tts, wav_duration_seconds
from app.providers.parsing import parse_chat_stream_line
from app.services.costs import estimate_cost
from app.services.safety import (
    SYSTEM_PROMPT,
    build_messages,
    clean_model_text,
    demo_answer,
    is_emergency,
    is_prescribing,
    needs_grounding,
    public_sources,
    spoken_text,
)
from app.services.text_processing import chunk_pages, keyword_score, sources_used_by_answer, validate_upload
from app.services.text_processing import PageText


def test_prescribing_is_blocked_and_symptom_questions_can_be_education():
    assert is_prescribing("What dose should I prescribe?")
    assert needs_grounding("Explain fever symptoms")
    assert not is_prescribing("Explain fever symptoms")
    messages = build_messages([], "Explain fever symptoms", [], None, education=True)
    assert "not a diagnosis" in messages[0].content.lower()
    assert "cannot see ct" in messages[0].content.lower()


def test_model_citation_glyphs_are_removed_before_speech():
    raw = "The badge is amber【1†L2-L4】."
    assert clean_model_text(raw) == "The badge is amber."
    assert "【" not in spoken_text("**Amber** crane [1]")
    assert spoken_text("**Amber** crane [1]") == "Amber crane"


def test_encryption_roundtrip_and_hint():
    secret = "gsk_test_key_value_1234"
    stored = encrypt_secret(secret)
    assert secret not in stored
    assert decrypt_secret(stored) == secret
    assert secret_hint(secret).endswith("1234")
    assert "gsk_test" not in secret_hint(secret)


def test_redact_removes_bearer_and_groq_keys():
    cleaned = redact("Authorization failed bearer gsk_supersecretvalue for sk-live-abcdef")
    assert "gsk_supersecretvalue" not in cleaned
    assert "sk-live-abcdef" not in cleaned
    assert "[redacted]" in cleaned


def test_validate_and_chunk_pages():
    assert validate_upload("notes.txt", b"Amber crane badge", 1024) == ".txt"
    try:
        validate_upload("notes.exe", b"abc", 1024)
    except ValueError as exc:
        assert "PDF" in str(exc)
    pages = [PageText(1, "Amber crane badge is issued at the Oak Training Desk. " * 20), PageText(2, "Visiting hours are 10:00 to 18:00.")]
    chunks = chunk_pages(pages, size=200, overlap=20)
    assert chunks[0].page_number == 1
    assert any(chunk.page_number == 2 for chunk in chunks)
    assert keyword_score("amber crane badge", chunks[0].text) > 0
    disclaimer = "This FAQ does not explain symptoms, tests, or medicines. It is fictional training material."
    assert keyword_score("Explain fever symptoms", disclaimer) == 0
    assert keyword_score("What color is the visitor badge?", "The amber crane badge is the visitor badge.") > 0
    badge = {"text": "The amber crane badge is the visitor badge at the Oak Training Desk."}
    assert sources_used_by_answer("The visitor badge is the amber crane badge.", [badge]) == [badge]
    assert sources_used_by_answer(
        "Blood cancer is a group of diseases that affect blood cells. Contact a qualified healthcare professional.",
        [badge],
    ) == []
    disclaimer = {
        "text": "FICTIONAL TRAINING MATERIAL. This is not medical advice and not for patient care. The amber crane badge is the visitor badge.",
    }
    assert sources_used_by_answer(
        "The provided excerpts do not contain information about blood cancer. Frequent infections do not replace a clinical visit.",
        [disclaimer, badge],
    ) == []
    diabetes = {
        "text": "Diabetes is a group of conditions in which blood glucose is higher than normal. Insulin helps glucose move from the blood into cells. Common types include type 1 diabetes.",
    }
    assert sources_used_by_answer(
        "Blood cancers affect the blood, bone marrow, or lymphatic system. Leukemia is uncontrolled growth of abnormal white blood cells. Fatigue and unexplained weight loss can occur.",
        [diabetes, badge],
        question="Explain about blood cancer and symptoms",
    ) == []
    assert sources_used_by_answer(
        "The visitor badge is the amber crane badge.",
        [badge],
        question="What color is the visitor badge?",
    ) == [badge]


def test_costs_are_not_invented():
    extra = {"list_price": {"input_per_million": 0.5, "output_per_million": 1}}
    assert estimate_cost(extra, input_tokens=None, output_tokens=None) == (None, "unavailable")
    amount, basis = estimate_cost(extra, input_tokens=1_000_000, output_tokens=None)
    assert basis == "configured_list_price_partial"
    assert amount == 0.5
    assert estimate_cost({}, input_tokens=10, output_tokens=10)[1] == "unavailable"


def test_safety_prompt_and_emergency_and_demo_label():
    assert "diagnose" in SYSTEM_PROMPT.lower()
    assert "prescribe" in SYSTEM_PROMPT.lower()
    assert "never invent citations" in SYSTEM_PROMPT.lower()
    assert is_emergency("I have chest pain and cannot breathe")
    sources = [
        {
            "document_title": "Fictional policy",
            "page_number": 2,
            "score_label": "keyword_overlap",
            "score": 1,
            "text": "The amber crane badge is the visitor badge.",
            "retrieval_mode": "keyword",
            "document_id": "doc",
            "chunk_id": "chunk",
        }
    ]
    demo = demo_answer(sources)
    assert "Demo mode" in demo
    assert "not an AI-generated" in demo
    assert "amber crane badge" in demo
    published = public_sources(sources)
    assert len(published) == 1
    messages = build_messages([], "What color is the badge?", sources, "keyword")
    assert "[1]" in messages[0].content
    assert "keyword overlap" in messages[0].content


def test_tts_split_and_wav_concat():
    parts = split_for_tts("Sentence one. " * 30, 200)
    assert len(parts) > 1
    assert all(len(part) <= 200 for part in parts)
    first = _wav()
    second = _wav()
    merged = concat_wavs([first, second])
    with wave.open(io.BytesIO(merged), "rb") as handle:
        assert handle.getnframes() == 160
    # Groq Orpheus leaves the RIFF and data sizes as 0xFFFFFFFF. Joining those
    # files used to copy that frame count into the output header and crash.
    unknown = _unknown_length_wav()
    repaired = concat_wavs([unknown, unknown])
    with wave.open(io.BytesIO(repaired), "rb") as handle:
        assert handle.getnframes() == 160
        assert handle.getframerate() == 8000
    assert wav_duration_seconds(repaired) == 160 / 8000


def test_stream_parser_does_not_invent_usage():
    text, usage = parse_chat_stream_line('data: {"choices":[{"delta":{"content":"Hi"}}]}')
    assert text == "Hi"
    assert usage is None
    _, done = parse_chat_stream_line("data: [DONE]")
    assert done is None


def _wav() -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(b"\x00\x00" * 80)
    return buffer.getvalue()


def _unknown_length_wav() -> bytes:
    blob = bytearray(_wav())
    blob[4:8] = b"\xff\xff\xff\xff"
    data_at = blob.find(b"data")
    blob[data_at + 4 : data_at + 8] = b"\xff\xff\xff\xff"
    return bytes(blob)
