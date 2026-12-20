from fastapi.testclient import TestClient

from app.providers.types import LLMResult, RuntimeConfig, TranscriptResult
from app.services import consultation as consult_mod
from app.services.clinical_interview import finish_prompt
from app.services.gateway import GatewayCall
from tests.conftest import login

TAMIL_FEVER = "எனக்கு மூன்று நாட்களாக காய்ச்சல் இருக்கிறது. இருமலும் இருக்கிறது."
TANGLISH_FEVER = "Enakku three days ah fever irukku, cough um irukku."
ENGLISH_FEVER = "I have had a fever for three days and a dry cough."


def _llm_config() -> RuntimeConfig:
    return RuntimeConfig(
        provider_id="00000000-0000-0000-0000-000000000011",
        name="Groq chat",
        vendor="groq",
        capability="llm",
        api_base_url="https://example.invalid",
        api_key="test-key",
        model="openai/gpt-oss-120b",
        temperature=0.2,
        max_output_tokens=800,
        timeout_seconds=30,
        retry_count=0,
    )


def _mock_interview(monkeypatch, question: str) -> None:
    config = _llm_config()

    async def fake_resolve(session, capability):
        if capability == "llm":
            return config, None, False
        return None, None, False

    async def fake_chat(session, user_id, messages):
        return GatewayCall(
            LLMResult(
                text=f'{{"next_question":"{question}","interview_ready_to_finish":false}}',
                model=config.model,
                input_tokens=10,
                output_tokens=20,
                latency_ms=5,
            ),
            config,
            False,
            None,
            "test",
        )

    monkeypatch.setattr(consult_mod._gateway, "resolve", fake_resolve)
    monkeypatch.setattr(consult_mod, "_chat", fake_chat)


def test_start_does_not_require_a_language_choice(client: TestClient):
    login(client)
    started = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-AUTO"})
    assert started.status_code == 200, started.text
    payload = started.json()
    assert payload["language"] == "en"
    assert payload["language_status"] == "Detecting language..."
    assert "demonstration interview" in payload["messages"][0]["content"]
    assert "உடல்நல" in payload["messages"][0]["content"]


def test_english_consultation_keeps_english_follow_up(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "When did the fever start?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-EN"}).json()["id"]
    response = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": ENGLISH_FEVER})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["preferred_language"] == "en"
    assert payload["detected_language"] == "en"
    assert payload["messages"][-1]["content"] == "When did the fever start?"
    user_message = next(message for message in payload["messages"] if message["role"] == "user")
    assert user_message["content"] == ENGLISH_FEVER
    assert user_message["metadata"]["language_code"] == "en"
    assert user_message["metadata"]["language_detection_confidence"] is None


def test_tamil_consultation_persists_tamil_script(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "காய்ச்சல் எப்போது தொடங்கியது?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-TA"}).json()["id"]
    response = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": TAMIL_FEVER})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["preferred_language"] == "ta"
    assert payload["detected_language"] == "ta"
    assert payload["language_status"] == "Tamil detected"
    user_message = next(message for message in payload["messages"] if message["role"] == "user")
    assert user_message["content"] == TAMIL_FEVER
    assert user_message["metadata"]["original_transcript"] == TAMIL_FEVER
    assert payload["messages"][-1]["content"] == "காய்ச்சல் எப்போது தொடங்கியது?"
    stored = client.get(f"/api/v1/consultations/{consultation_id}/transcript")
    assert stored.status_code == 200
    assert any(TAMIL_FEVER == message["content"] for message in stored.json()["messages"])


def test_tanglish_consultation_prefers_tamil(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "காய்ச்சல் எத்தனை நாட்களாக இருக்கிறது?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-MIX"}).json()["id"]
    response = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": TANGLISH_FEVER})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["preferred_language"] == "ta"
    assert payload["mixed_language"] is True
    user_message = next(message for message in payload["messages"] if message["role"] == "user")
    assert user_message["content"] == TANGLISH_FEVER


def test_language_switch_updates_preferred_language(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "Where is the headache?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-SWITCH"}).json()["id"]
    first = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "I have a headache."})
    assert first.json()["preferred_language"] == "en"
    _mock_interview(monkeypatch, "வலி எப்போது அதிகமானது?")
    second = client.post(
        f"/api/v1/consultations/{consultation_id}/messages",
        json={"text": "வலி நேற்று இரவு முதல் அதிகமாக இருக்கிறது."},
    )
    assert second.status_code == 200, second.text
    payload = second.json()
    assert payload["preferred_language"] == "ta"
    assert payload["is_language_switch"] is True
    contents = [message["content"] for message in payload["messages"]]
    assert "I have a headache." in contents
    assert "வலி நேற்று இரவு முதல் அதிகமாக இருக்கிறது." in contents


def test_short_no_does_not_switch_tamil_consultation(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "வேறு அறிகுறி இருக்கிறதா?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-SHORT"}).json()["id"]
    client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": TAMIL_FEVER})
    response = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "no"})
    assert response.status_code == 200, response.text
    assert response.json()["preferred_language"] == "ta"
    assert response.json()["is_language_switch"] is False


def test_pause_and_resume_keep_tamil_language(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "இருமல் எப்போது தொடங்கியது?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-PAUSE"}).json()["id"]
    client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": TAMIL_FEVER})
    paused = client.post(f"/api/v1/consultations/{consultation_id}/pause")
    assert paused.status_code == 200
    assert paused.json()["preferred_language"] == "ta"
    resumed = client.post(f"/api/v1/consultations/{consultation_id}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "interviewing"
    assert resumed.json()["preferred_language"] == "ta"


def test_voice_turn_uses_provider_language_metadata(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "காய்ச்சல் எப்போது தொடங்கியது?")

    async def fake_transcribe(session, user_id, audio, filename, mime_type, language):
        assert language is None
        config = RuntimeConfig(
            provider_id="00000000-0000-0000-0000-000000000012",
            name="Groq Whisper",
            vendor="groq",
            capability="stt",
            api_base_url="https://example.invalid",
            api_key="test-key",
            model="whisper-large-v3-turbo",
            temperature=None,
            max_output_tokens=None,
            timeout_seconds=30,
            retry_count=0,
        )
        return GatewayCall(
            TranscriptResult(
                text=TAMIL_FEVER,
                language="ta",
                duration_seconds=2.0,
                duration_source="provider_reported",
                model=config.model,
                latency_ms=8,
                language_confidence=None,
            ),
            config,
            False,
            None,
            "test",
        )

    from app.api.v1 import consultations as consult_api

    monkeypatch.setattr(consult_api._gateway, "transcribe", fake_transcribe)
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-VOICE-TA"}).json()["id"]
    response = client.post(
        f"/api/v1/consultations/{consultation_id}/voice-turn",
        files={"file": ("speech.webm", b"fake-audio", "audio/webm")},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["transcript"] == TAMIL_FEVER
    assert payload["detected_language"] == "ta"
    assert payload["language_detection_confidence"] is None


def test_tamil_done_phrase_finishes_in_tamil(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "வேறு ஏதாவது இருக்கிறதா?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-DONE-TA"}).json()["id"]
    client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": TAMIL_FEVER})
    response = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "அவ்வளவுதான்"})
    assert response.status_code == 200, response.text
    assert response.json()["messages"][-1]["content"] == finish_prompt("ta")
    assert response.json()["ready_to_finish"] is True


def _summary_json() -> str:
    return (
        '{"chief_complaint":"Fever for three days","history_of_present_illness":"Patient reported fever for three days.",'
        '"symptoms_reported":"Fever and cough","symptom_onset":"Three days ago","duration":"Three days","frequency":"Not provided",'
        '"severity":"Not provided","progression":"Not provided","associated_symptoms":"Cough","aggravating_factors":"Not provided",'
        '"relieving_factors":"Not provided","relevant_medical_history":"Not provided","reported_medication_history":"Not provided",'
        '"reported_allergies":"Not provided","safety_screening_results":"No warning phrase matched.",'
        '"important_patient_statements":"Patient reported fever for three days.","missing_information":"Severity",'
        '"items_requiring_clarification":"Severity","overall_discussion_summary":"The patient reported fever and cough for three days."}'
    )


def _mock_summary(monkeypatch) -> None:
    config = RuntimeConfig(
        provider_id="00000000-0000-0000-0000-000000000013",
        name="Groq summary",
        vendor="groq",
        capability="summary",
        api_base_url="https://example.invalid",
        api_key="test-key",
        model="openai/gpt-oss-120b",
        temperature=0.2,
        max_output_tokens=2048,
        timeout_seconds=30,
        retry_count=0,
    )

    async def fake_resolve(session, capability):
        return config, None, False

    async def fake_summary_chat(session, user_id, messages):
        system = messages[0].content
        assert "Write every summary field in English" in system
        return GatewayCall(
            LLMResult(text=_summary_json(), model=config.model, input_tokens=12, output_tokens=40, latency_ms=5),
            config,
            False,
            None,
            "test",
        )

    monkeypatch.setattr(consult_mod._gateway, "resolve", fake_resolve)
    monkeypatch.setattr(consult_mod, "_summary_chat", fake_summary_chat)


def test_tamil_transcript_produces_english_summary(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "காய்ச்சல் எப்போது தொடங்கியது?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-SUM-TA"}).json()["id"]
    client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": TAMIL_FEVER})
    _mock_summary(monkeypatch)
    finished = client.post(f"/api/v1/consultations/{consultation_id}/finish")
    assert finished.status_code == 200, finished.text
    payload = finished.json()
    assert payload["summary_status"] == "generated"
    assert payload["summary_language"] == "en"
    assert payload["summary"]["chief_complaint"] == "Fever for three days"
    assert any(message["content"] == TAMIL_FEVER for message in payload["messages"])


def test_english_transcript_produces_english_summary(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "When did the fever start?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-SUM-EN"}).json()["id"]
    client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": ENGLISH_FEVER})
    _mock_summary(monkeypatch)
    finished = client.post(f"/api/v1/consultations/{consultation_id}/finish")
    assert finished.status_code == 200, finished.text
    assert finished.json()["summary"]["overall_discussion_summary"]
    assert finished.json()["summary_language"] == "en"


def test_mixed_transcript_produces_english_summary(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "காய்ச்சல் எத்தனை நாட்களாக இருக்கிறது?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-SUM-MIX"}).json()["id"]
    client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": TANGLISH_FEVER})
    _mock_summary(monkeypatch)
    finished = client.post(f"/api/v1/consultations/{consultation_id}/finish")
    assert finished.status_code == 200, finished.text
    assert finished.json()["summary_language"] == "en"
    assert any(message["content"] == TANGLISH_FEVER for message in finished.json()["messages"])


def test_summary_failure_keeps_tamil_transcript(client: TestClient, monkeypatch):
    _mock_interview(monkeypatch, "காய்ச்சல் எப்போது தொடங்கியது?")
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-SUM-FAIL"}).json()["id"]
    client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": TAMIL_FEVER})
    finished = client.post(f"/api/v1/consultations/{consultation_id}/finish")
    assert finished.status_code == 200, finished.text
    assert finished.json()["summary"] is None
    detail = client.get(f"/api/v1/consultations/{consultation_id}")
    assert any(message["content"] == TAMIL_FEVER for message in detail.json()["messages"])
