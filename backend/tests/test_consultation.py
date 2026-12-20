from pathlib import Path

from fastapi.testclient import TestClient

from app.services.clinical_interview import (
    FINISH_PROMPT,
    SummaryDraft,
    covered_topics,
    fallback_interview_turn,
    guard_unmentioned,
    parse_interview_turn,
    parse_summary,
    patient_done,
    question_repeats_covered_topic,
)
from app.services.consultation_safety import match_rule
from tests.conftest import login


def _summary(**overrides) -> SummaryDraft:
    payload = {
        "chief_complaint": "Headache",
        "history_of_present_illness": "Headache for three days",
        "symptoms_reported": "Headache",
        "symptom_onset": "Three days ago",
        "duration": "Three days",
        "frequency": "Not provided",
        "severity": "Not provided",
        "progression": "Not provided",
        "associated_symptoms": "Not provided",
        "aggravating_factors": "Not provided",
        "relieving_factors": "Not provided",
        "relevant_medical_history": "Diabetes",
        "reported_medication_history": "Paracetamol",
        "reported_allergies": "Penicillin",
        "safety_screening_results": "No warning phrase matched.",
        "important_patient_statements": "I have had a headache for three days.",
        "missing_information": "Severity",
        "items_requiring_clarification": "Severity",
        "overall_discussion_summary": "The patient reported a headache for three days.",
    }
    payload.update(overrides)
    return SummaryDraft.model_validate(payload)


def test_safety_rules_are_independent_of_the_model():
    hit = match_rule("I have chest pain")
    assert hit is not None
    assert hit["rule_id"] == "placeholder-emergency-phrases"


def test_interview_json_rejects_duplicate_style_and_diagnosis():
    assert parse_interview_turn('{"next_question":"Where is the pain?","interview_ready_to_finish":false}') is not None
    assert parse_interview_turn('{"next_question":"Do you have any known allergies?","interview_ready_to_finish":false}') is not None
    assert parse_interview_turn('{"next_question":"You have migraine. Where is it? Also when?"} ') is None
    combined = '{"next_question":"Where is the pain and how severe is it on a scale of 1-10?","interview_ready_to_finish":false}'
    assert parse_interview_turn(combined) is None


LONG_HEADACHE_ANSWER = (
    "Hello Doctor, I am having a headache for the past 3 days. The pain is mostly on the right side of my head, "
    "near my forehead and temple. It started mildly but yesterday I have become more severe. I would rate the pain "
    "around 6 out of 10. It comes and goes during the day. sometimes I feel nauseous and But I haven't I'm not permitted. "
    "I also feel uncomfortable when I look bright lights. I Have been sleeping poorly for the last few days because of work. "
    "I had headaches before This one feels little stronger than usual. I Have not taken any medicine yet. "
    "I do not remember having any major medical conditions. I'm I am not sure if anything specific triggers the headache. "
    "I want to understand what might be causing it."
)


def test_long_answer_covers_topics_already_spoken():
    transcript = [
        ("assistant", "What health concern would you like to describe?"),
        ("user", LONG_HEADACHE_ANSWER),
    ]
    covered = covered_topics(transcript)
    assert {"location", "duration", "severity", "frequency", "progression", "associated", "medications", "history", "previous"} <= covered
    assert question_repeats_covered_topic("How long does each headache episode usually last?", transcript)
    assert question_repeats_covered_topic("Where is the headache located?", transcript)
    follow_up = fallback_interview_turn(transcript, ["Where is the headache located?"])
    assert "how long" not in follow_up.next_question.lower()
    assert "where" not in follow_up.next_question.lower()
    assert follow_up.next_question == "Do you have any known allergies?"
    assert not question_repeats_covered_topic(
        "Is there anything that seems to relieve your headache, such as rest, medication, or other measures?",
        transcript,
    )
    assert patient_done("No. that's it")
    assert patient_done("finished")
    assert patient_done("No", "Is there anything else you want the doctor to know before we finish?")
    assert patient_done(
        "The headache started three days ago. I have no known allergies. That is all I can remember for now."
    )
    closing_asked = fallback_interview_turn(
        transcript,
        ["Do you have any known allergies?", "Is there anything else you want the doctor to know before we finish?"],
    )
    assert closing_asked.next_question == FINISH_PROMPT


def test_summary_does_not_keep_unmentioned_medicines():
    guarded = guard_unmentioned(_summary(), "I have had a headache for three days.")
    assert guarded.reported_medication_history == "Not provided"
    assert guarded.reported_allergies == "Not provided"
    assert guarded.relevant_medical_history == "Not provided"
    assert parse_summary(guarded.model_dump_json()) is not None


def test_summary_list_fields_are_accepted():
    parsed = parse_summary(
        '{"chief_complaint":"Fever","history_of_present_illness":"Fever for two days",'
        '"symptoms_reported":"Fever","symptom_onset":"Two days ago","duration":"Two days",'
        '"frequency":"Not provided","severity":"Not provided","progression":"Not provided",'
        '"associated_symptoms":"Headache","aggravating_factors":"Not provided",'
        '"relieving_factors":"Not provided","relevant_medical_history":"Not provided",'
        '"reported_medication_history":"Not provided","reported_allergies":"None reported",'
        '"safety_screening_results":"No warning phrase matched.",'
        '"important_patient_statements":["I have a fever.","The headache is on the right side."],'
        '"missing_information":"Medicines","items_requiring_clarification":"Temperature",'
        '"overall_discussion_summary":"The patient reported fever and a right-sided headache."}'
    )
    assert parsed is not None
    assert "I have a fever." in parsed.important_patient_statements
    assert "right side" in parsed.important_patient_statements


def test_legacy_summary_fields_still_parse():
    parsed = parse_summary(
        '{"chief_complaint":"Headache","history_of_present_illness":"Three days","symptoms_reported":"Headache",'
        '"onset_and_duration":"Three days","severity":"Not collected","associated_symptoms":"Not collected",'
        '"relevant_medical_history":"Not collected","reported_medication_history":"Not collected",'
        '"reported_allergies":"Not collected","safety_screening_results":"None","information_not_collected":"Severity",'
        '"overall_discussion_summary":"Headache for three days."}'
    )
    assert parsed is not None
    assert parsed.symptom_onset == "Three days"
    assert parsed.missing_information == "Severity"


def test_model_unavailable_keeps_the_transcript(client: TestClient):
    login(client)
    started = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-TEST", "language": "en"})
    assert started.status_code == 200, started.text
    assert started.json()["language"] == "en"
    consultation_id = started.json()["id"]
    response = client.post(
        f"/api/v1/consultations/{consultation_id}/messages",
        json={"text": "I have had a headache for three days"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert any(message["content"] == "I have had a headache for three days" for message in payload["messages"])
    assert payload["model_unavailable"] is True
    transcript = client.get(f"/api/v1/consultations/{consultation_id}/transcript")
    assert transcript.status_code == 200
    assert any("headache" in message["content"] for message in transcript.json()["messages"])


def test_pause_resume_and_summary_retry_without_silent_fallback(client: TestClient):
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-PAUSE", "language": "en"}).json()["id"]
    client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "I have had a headache for three days"})
    paused = client.post(f"/api/v1/consultations/{consultation_id}/pause")
    assert paused.status_code == 200, paused.text
    assert paused.json()["status"] == "paused"
    blocked = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "It is worse at night"})
    assert blocked.status_code == 400
    resumed = client.post(f"/api/v1/consultations/{consultation_id}/resume")
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "interviewing"
    finished = client.post(f"/api/v1/consultations/{consultation_id}/finish")
    assert finished.status_code == 200, finished.text
    assert finished.json()["status"] == "finished"
    assert finished.json()["summary"] is None
    assert finished.json()["summary_error"]
    assert finished.json()["summary_error_category"] == "missing_configuration"
    retry = client.post(f"/api/v1/consultations/{consultation_id}/summary/generate")
    assert retry.status_code == 400
    assert "transcript was kept" in retry.json()["detail"].lower()


def test_repeated_covered_question_is_replaced(client: TestClient, monkeypatch):
    from app.providers.types import LLMResult, RuntimeConfig
    from app.services import consultation as consult_mod
    from app.services.gateway import GatewayCall

    config = RuntimeConfig(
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

    async def fake_resolve(session, capability):
        return config, None, False

    async def fake_chat(session, user_id, messages):
        return GatewayCall(
            LLMResult(
                text='{"next_question":"How long does each headache episode usually last?","interview_ready_to_finish":false}',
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
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-LONG", "language": "en"}).json()["id"]
    response = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": LONG_HEADACHE_ANSWER})
    assert response.status_code == 200, response.text
    last = response.json()["messages"][-1]["content"]
    assert last != "How long does each headache episode usually last?"
    assert last == "Do you have any known allergies?"


def test_closing_answer_stops_repeated_finish_question(client: TestClient, monkeypatch):
    from app.providers.types import LLMResult, RuntimeConfig
    from app.services import consultation as consult_mod
    from app.services.gateway import GatewayCall

    config = RuntimeConfig(
        provider_id="00000000-0000-0000-0000-000000000003",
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

    async def fake_resolve(session, capability):
        return config, None, False

    async def fake_chat(session, user_id, messages):
        return GatewayCall(
            LLMResult(
                text='{"next_question":"Is there anything else you want the doctor to know before we finish?","interview_ready_to_finish":true}',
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
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-DONE", "language": "en"}).json()["id"]
    first = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": LONG_HEADACHE_ANSWER})
    assert first.status_code == 200, first.text
    second = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "No. that's it"})
    assert second.status_code == 200, second.text
    assert second.json()["messages"][-1]["content"] == FINISH_PROMPT
    assert second.json()["ready_to_finish"] is True
    third = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "No"})
    assert third.status_code == 200, third.text
    assistant_lines = [message["content"] for message in third.json()["messages"] if message["role"] == "assistant"]
    assert assistant_lines[-1] == FINISH_PROMPT
    assert assistant_lines.count("Is there anything else you want the doctor to know before we finish?") == 1


COMPLETE_HEADACHE_ANSWER = (
    "The headache started gradually three days ago. It was mild initially, but it became worse yesterday. "
    "The pain is usually around six out of ten. Sometimes it increases to seven. I feel nauseous occasionally, "
    "especially when the headache becomes stronger. I have not vomited. Bright light makes the headache uncomfortable. "
    "I do not think normal sounds make it worse. I do not have a fever. I have not noticed any weakness or difficulty speaking. "
    "My vision seems normal. I have experienced headaches in the past, but not this severe. I have been working late and "
    "sleeping only around five hours each night. I have not taken any medication for this headache. I have no known allergies "
    "that I am aware of. That is all I can remember for now."
)


def test_complete_answer_that_says_thats_all_does_not_ask_again(client: TestClient):
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-ALL", "language": "en"}).json()["id"]
    response = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": COMPLETE_HEADACHE_ANSWER})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["messages"][-1]["content"] == FINISH_PROMPT
    assert payload["ready_to_finish"] is True
    assert "location" not in payload["messages"][-1]["content"].lower()
    again = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "That is all I can remember for now."})
    assert again.status_code == 200, again.text
    assistant_lines = [message["content"] for message in again.json()["messages"] if message["role"] == "assistant"]
    assert assistant_lines[-1] == FINISH_PROMPT
    assert assistant_lines.count(FINISH_PROMPT) == 1


def test_voice_turn_without_stt_does_not_invent_a_transcript(client: TestClient):
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-VOICE", "language": "en"}).json()["id"]
    response = client.post(
        f"/api/v1/consultations/{consultation_id}/voice-turn",
        files={"file": ("speech.webm", b"not-real-audio", "audio/webm")},
    )
    assert response.status_code == 502
    detail = client.get(f"/api/v1/consultations/{consultation_id}")
    assert all(message["role"] != "user" for message in detail.json()["messages"])


def test_emergency_phrase_stops_the_interview(client: TestClient):
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-SAFE", "language": "en"}).json()["id"]
    response = client.post(
        f"/api/v1/consultations/{consultation_id}/messages",
        json={"text": "I have chest pain and I cannot breathe"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["status"] == "escalated"
    assert payload["escalation_reason"]
    blocked = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "It started today"})
    assert blocked.status_code == 400


def test_dashboard_counts_consultations(client: TestClient):
    login(client)
    client.post("/api/v1/consultations", json={"demo_patient": "DEMO-DASH", "language": "en"})
    dashboard = client.get("/api/v1/consultations/dashboard")
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["total_consultations"] >= 1
    assert dashboard.json()["active_discussions"] >= 1
    assert "pending_doctor_reviews" in dashboard.json()


def _hosted_summary_json() -> str:
    return (
        '{"chief_complaint":"Headache for three days","history_of_present_illness":"Patient reported a headache for three days.",'
        '"symptoms_reported":"Headache","symptom_onset":"Three days ago","duration":"Three days","frequency":"Not provided",'
        '"severity":"Not provided","progression":"Not provided","associated_symptoms":"Not provided",'
        '"aggravating_factors":"Not provided","relieving_factors":"Not provided","relevant_medical_history":"Not provided",'
        '"reported_medication_history":"Paracetamol","reported_allergies":"Penicillin","safety_screening_results":"No warning phrase matched.",'
        '"important_patient_statements":"I have had a headache for three days.","missing_information":"Severity",'
        '"items_requiring_clarification":"Severity","overall_discussion_summary":"The patient reported a headache for three days."}'
    )


def test_mocked_medgemma_summary_can_be_edited_and_reviewed(client: TestClient, monkeypatch):
    from app.providers.types import LLMResult, RuntimeConfig
    from app.services import consultation as consult_mod
    from app.services.gateway import GatewayCall

    config = RuntimeConfig(
        provider_id="00000000-0000-0000-0000-000000000001",
        name="MedGemma summary",
        vendor="huggingface",
        capability="summary",
        api_base_url="https://example.invalid",
        api_key="test-key",
        model="google/medgemma-27b-text-it",
        temperature=0.2,
        max_output_tokens=2048,
        timeout_seconds=30,
        retry_count=0,
    )

    async def fake_resolve(session, capability):
        return config, None, False

    async def fake_summary_chat(session, user_id, messages):
        return GatewayCall(
            LLMResult(text=_hosted_summary_json(), model=config.model, input_tokens=12, output_tokens=40, latency_ms=8),
            config,
            False,
            None,
            "test",
        )

    monkeypatch.setattr(consult_mod._gateway, "resolve", fake_resolve)
    monkeypatch.setattr(consult_mod, "_summary_chat", fake_summary_chat)
    login(client)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-REVIEW", "language": "en"}).json()["id"]
    first = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "I have had a headache for three days"})
    second = client.post(f"/api/v1/consultations/{consultation_id}/messages", json={"text": "It is worse in the evening"})
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert len(second.json()["messages"]) >= 3
    finished = client.post(f"/api/v1/consultations/{consultation_id}/finish")
    assert finished.status_code == 200, finished.text
    payload = finished.json()
    assert payload["summary_status"] == "generated"
    assert payload["summary_model"] == "google/medgemma-27b-text-it"
    assert payload["summary"]["reported_medication_history"] == "Not provided"
    assert payload["summary"]["reported_allergies"] == "Not provided"
    assert "Paracetamol" not in payload["summary"]["reported_medication_history"]
    queue = client.get("/api/v1/consultations/review-queue")
    assert queue.status_code == 200, queue.text
    assert any(item["id"] == consultation_id for item in queue.json())
    edited = client.put(
        f"/api/v1/consultations/{consultation_id}/summary",
        json={"updates": {"severity": "Patient reported the headache as moderate."}},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["summary_status"] == "edited"
    assert edited.json()["summary"]["severity"] == "Patient reported the headache as moderate."
    assert edited.json()["original_summary"]["severity"] == "Not provided"
    reviewed = client.post(f"/api/v1/consultations/{consultation_id}/review", json={"note": "Synthetic review"})
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["summary_status"] == "reviewed"
    assert reviewed.json()["reviewed_at"]
    dashboard = client.get("/api/v1/consultations/dashboard")
    assert dashboard.json()["summaries_generated"] >= 1
    assert dashboard.json()["pending_doctor_reviews"] == 0


def test_frontend_does_not_contain_provider_secrets():
    root = Path(__file__).resolve().parents[2] / "frontend" / "src"
    text = "\n".join(path.read_text(encoding="utf-8") for path in root.rglob("*") if path.suffix in {".ts", ".tsx"})
    assert "gsk_" not in text
    assert "hf_" not in text
    assert "SUMMARY_API_KEY" not in text
