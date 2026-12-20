from fastapi.testclient import TestClient

from app.providers.errors import ProviderError
from app.providers.types import LLMResult, RuntimeConfig
from app.services.gateway import GatewayCall
from app.services.patient_simulation_prompt import (
    REQUIRED_INSTRUCTION,
    build_patient_prompt,
    enforce_patient_reply,
)
from tests.conftest import login

HIDDEN_MARKERS = (
    "hidden_case_context",
    "expected_diagnosis",
    "evaluation_rubric",
    "encrypted_hidden_case_context",
    "Viral upper respiratory tract infection",
    "Community-acquired pneumonia",
    "Unstable angina",
)


def _config() -> RuntimeConfig:
    return RuntimeConfig(
        provider_id="00000000-0000-0000-0000-000000000002",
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


def _mock_patient(monkeypatch, replies: list[str] | None = None, error: Exception | None = None):
    from app.services import patient_simulation as simulation

    captured: list[list] = []
    queue = list(replies or ["I've been feeling unwell for three days. My nose is blocked and my throat is sore."])

    async def fake_chat(session, user_id, messages):
        captured.append(messages)
        if error is not None:
            raise error
        text = queue.pop(0) if queue else "I'm not sure."
        config = _config()
        return GatewayCall(
            LLMResult(text=text, model=config.model, input_tokens=10, output_tokens=20, latency_ms=5),
            config,
            False,
            None,
            "test",
        )

    monkeypatch.setattr(simulation, "_chat", fake_chat)
    return captured


def _first_case(client: TestClient) -> dict:
    cases = client.get("/api/v1/patient-simulation/cases")
    assert cases.status_code == 200, cases.text
    payload = cases.json()
    assert len(payload) == 10
    return next(item for item in payload if item["case_name"] == "Common cold")


def _start_session(client: TestClient) -> dict:
    case = _first_case(client)
    created = client.post("/api/v1/patient-simulation/sessions", json={"case_id": case["id"]})
    assert created.status_code == 200, created.text
    started = client.post(f"/api/v1/patient-simulation/sessions/{created.json()['id']}/start")
    assert started.status_code == 200, started.text
    return started.json()


def test_prompt_requires_patient_persona():
    prompt = build_patient_prompt(
        patient_name="Meera Shah",
        patient_age=28,
        patient_gender="Female",
        case_name="Common cold",
        persona="Speaks simply.",
        hidden_context={"symptoms": "Runny nose", "symptom_duration": "Three days"},
        disclosed_facts=[],
    )
    assert REQUIRED_INSTRUCTION in prompt
    assert "first-person" in prompt
    assert "Do not reveal information the doctor has not asked about" in prompt
    assert "Runny nose" in prompt


def test_persona_guard_rejects_doctor_and_leaks():
    assert enforce_patient_reply("I've had a cough for three days.") == "I've had a cough for three days."
    assert enforce_patient_reply("As your doctor, I diagnose you with pneumonia.") is None
    assert enforce_patient_reply("The expected diagnosis is a common cold.") is None
    assert enforce_patient_reply("I am an AI language model.") is None


def test_case_listing_hides_hidden_context(client: TestClient):
    login(client)
    response = client.get("/api/v1/patient-simulation/cases")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert {item["case_name"] for item in payload} == {
        "Common cold",
        "COVID-like respiratory symptoms",
        "Pneumonia",
        "Diabetes mellitus",
        "Hypertension",
        "Migraine",
        "Gastritis",
        "Asthma",
        "Chest pain",
        "Anemia",
    }
    raw = response.text.lower()
    for marker in HIDDEN_MARKERS:
        assert marker.lower() not in raw
    detail = client.get(f"/api/v1/patient-simulation/cases/{payload[0]['id']}")
    assert detail.status_code == 200
    for marker in HIDDEN_MARKERS:
        assert marker.lower() not in detail.text.lower()
    assert "visible_description" in detail.json()


def test_session_creation_and_history(client: TestClient):
    login(client)
    case = _first_case(client)
    created = client.post("/api/v1/patient-simulation/sessions", json={"case_id": case["id"]})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["status"] == "ready"
    assert body["case_id"] == case["id"]
    assert body["patient"]["name"] == "Meera Shah"
    assert body["messages"] == []
    for marker in HIDDEN_MARKERS:
        assert marker.lower() not in created.text.lower()
    history = client.get(f"/api/v1/patient-simulation/sessions/{body['id']}/history")
    assert history.status_code == 200
    assert history.json()["id"] == body["id"]


def test_conversation_uses_patient_prompt_and_keeps_history(client: TestClient, monkeypatch):
    captured = _mock_patient(
        monkeypatch,
        [
            "I've been feeling unwell for three days. My nose is blocked and my throat is sore.",
            "No, I don't have any chest pain.",
        ],
    )
    login(client)
    session = _start_session(client)
    first = client.post(
        f"/api/v1/patient-simulation/sessions/{session['id']}/messages",
        json={"text": "What brings you to the hospital today?"},
    )
    assert first.status_code == 200, first.text
    assert first.json()["messages"][0]["role"] == "doctor"
    assert first.json()["messages"][1]["role"] == "patient"
    assert "nose is blocked" in first.json()["messages"][1]["message"]
    prompt = captured[0][0].content
    assert REQUIRED_INSTRUCTION in prompt
    assert "Meera Shah" in prompt
    assert "Runny nose" in prompt
    assert "Do not reveal information the doctor has not asked about" in prompt
    second = client.post(
        f"/api/v1/patient-simulation/sessions/{session['id']}/messages",
        json={"text": "Are you experiencing chest pain?"},
    )
    assert second.status_code == 200, second.text
    history_roles = [item.role for item in captured[1]]
    assert history_roles[0] == "system"
    assert "What brings you to the hospital today?" in captured[1][1].content
    assert "nose is blocked" in captured[1][2].content
    stored = client.get(f"/api/v1/patient-simulation/sessions/{session['id']}/history")
    assert len(stored.json()["messages"]) == 4
    for marker in HIDDEN_MARKERS:
        assert marker.lower() not in second.text.lower()


def test_progressive_disclosure_prompt_keeps_unasked_facts_hidden_from_doctor(client: TestClient, monkeypatch):
    captured = _mock_patient(monkeypatch, ["I've had a blocked nose and a sore throat."])
    login(client)
    session = _start_session(client)
    response = client.post(
        f"/api/v1/patient-simulation/sessions/{session['id']}/messages",
        json={"text": "What brings you in today?"},
    )
    assert response.status_code == 200, response.text
    prompt = captured[0][0].content
    assert "low-grade fever" in prompt
    assert "low-grade fever" not in response.text
    assert "paracetamol" not in response.text.lower()


def test_session_end_and_reset(client: TestClient, monkeypatch):
    _mock_patient(monkeypatch)
    login(client)
    session = _start_session(client)
    asked = client.post(
        f"/api/v1/patient-simulation/sessions/{session['id']}/messages",
        json={"text": "What brings you in today?"},
    )
    assert asked.status_code == 200, asked.text
    ended = client.post(f"/api/v1/patient-simulation/sessions/{session['id']}/end")
    assert ended.status_code == 200, ended.text
    assert ended.json()["status"] == "ended"
    assert ended.json()["ended_at"]
    blocked = client.post(
        f"/api/v1/patient-simulation/sessions/{session['id']}/messages",
        json={"text": "Any fever?"},
    )
    assert blocked.status_code == 400
    reset = client.post(f"/api/v1/patient-simulation/sessions/{session['id']}/reset")
    assert reset.status_code == 200, reset.text
    assert reset.json()["status"] == "ready"
    assert reset.json()["messages"] == []


def test_provider_failure_keeps_doctor_question(client: TestClient, monkeypatch):
    _mock_patient(monkeypatch, error=ProviderError("hosted model timeout", retryable=True))
    login(client)
    session = _start_session(client)
    failed = client.post(
        f"/api/v1/patient-simulation/sessions/{session['id']}/messages",
        json={"text": "What brings you in today?"},
    )
    assert failed.status_code == 502
    history = client.get(f"/api/v1/patient-simulation/sessions/{session['id']}/history")
    assert history.status_code == 200
    messages = history.json()["messages"]
    assert len(messages) == 1
    assert messages[0]["role"] == "doctor"
    assert messages[0]["message"] == "What brings you in today?"


def test_patient_reply_includes_spoken_audio_by_default(client: TestClient, monkeypatch):
    from app.services import patient_simulation as simulation

    _mock_patient(monkeypatch, ["I've been feeling unwell for three days."])

    async def fake_speak(session, user_id, text, language):
        assert "unwell" in text
        return {
            "demo_mode": False,
            "audio_id": "audio-1",
            "audio_url": "/api/v1/voice/audio/audio-1",
            "audio_base64": "UklGRg==",
            "mime_type": "audio/wav",
            "message": "Speech was generated as a complete audio file.",
            "streaming": False,
        }

    monkeypatch.setattr(simulation, "speak_patient_reply", fake_speak)
    login(client)
    session = _start_session(client)
    response = client.post(
        f"/api/v1/patient-simulation/sessions/{session['id']}/messages",
        json={"text": "What brings you in today?"},
    )
    assert response.status_code == 200, response.text
    audio = response.json()["audio"]
    assert audio["audio_url"] == "/api/v1/voice/audio/audio-1"
    assert audio["mime_type"] == "audio/wav"
    assert audio["audio_base64"]


def test_unauthenticated_case_list_is_rejected(client: TestClient):
    response = client.get("/api/v1/patient-simulation/cases")
    assert response.status_code == 401


def test_message_before_start_is_rejected(client: TestClient):
    login(client)
    case = _first_case(client)
    created = client.post("/api/v1/patient-simulation/sessions", json={"case_id": case["id"]})
    response = client.post(
        f"/api/v1/patient-simulation/sessions/{created.json()['id']}/messages",
        json={"text": "What brings you in today?"},
    )
    assert response.status_code == 400
