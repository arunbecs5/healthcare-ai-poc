import logging

import httpx
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.providers.errors import ProviderError
from app.services.summary_errors import classify_provider_error
from tests.conftest import login

SECRET = "hf_test_secret_do_not_log"
TRANSCRIPT_PHRASE = "synthetic headache phrase xyz"


def _summary_json() -> str:
    return (
        '{"chief_complaint":"Headache for three days","history_of_present_illness":"Patient reported a headache for three days.",'
        '"symptoms_reported":"Headache","symptom_onset":"Three days ago","duration":"Three days","frequency":"Not provided",'
        '"severity":"Not provided","progression":"Not provided","associated_symptoms":"Not provided",'
        '"aggravating_factors":"Not provided","relieving_factors":"Not provided","relevant_medical_history":"Not provided",'
        '"reported_medication_history":"Not provided","reported_allergies":"Not provided","safety_screening_results":"No warning phrase matched.",'
        '"important_patient_statements":"I have had a headache for three days.","missing_information":"Severity",'
        '"items_requiring_clarification":"Severity","overall_discussion_summary":"The patient reported a headache for three days."}'
    )


def _chat_ok(text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "google/medgemma-27b-text-it",
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 40},
        },
    )


def _enable_summary(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("SUMMARY_MAX_RETRIES", "0")
    monkeypatch.setenv("SUMMARY_RETRY_BACKOFF_SECONDS", "0")
    get_settings.cache_clear()
    login(client)
    providers = client.get("/api/v1/providers").json()
    row = next(item for item in providers if item["capability"] == "summary")
    payload = {
        "name": row["name"],
        "vendor": row["vendor"],
        "capability": row["capability"],
        "api_base_url": "https://medgemma.example.invalid/v1",
        "model_name": "google/medgemma-27b-text-it",
        "api_key": SECRET,
        "temperature": 0.2,
        "max_output_tokens": 2048,
        "timeout_seconds": 5,
        "retry_count": 0,
        "enabled": True,
        "is_default": True,
        "is_fallback": False,
        "extra_config": row["extra_config"],
    }
    updated = client.put(f"/api/v1/providers/{row['id']}", json=payload)
    assert updated.status_code == 200, updated.text
    assert SECRET not in updated.text
    policy = client.put(
        "/api/v1/providers/policies/summary",
        json={"default_provider_id": row["id"], "fallback_provider_id": None, "privacy_fallback_allowed": False},
    )
    assert policy.status_code == 200, policy.text


_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _install_transport(monkeypatch, handler) -> None:
    transport = httpx.MockTransport(handler)

    def factory(*args, **kwargs):
        kwargs["transport"] = transport
        return _REAL_ASYNC_CLIENT(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)


def _finish_consultation(client: TestClient, demo: str = "DEMO-SUMMARY") -> str:
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": demo, "language": "en"}).json()["id"]
    posted = client.post(
        f"/api/v1/consultations/{consultation_id}/messages",
        json={"text": f"I have had a {TRANSCRIPT_PHRASE} for three days"},
    )
    assert posted.status_code == 200, posted.text
    finished = client.post(f"/api/v1/consultations/{consultation_id}/finish")
    return consultation_id, finished


def _assert_transcript_kept(client: TestClient, consultation_id: str) -> None:
    transcript = client.get(f"/api/v1/consultations/{consultation_id}/transcript")
    assert transcript.status_code == 200, transcript.text
    assert any(TRANSCRIPT_PHRASE in message["content"] for message in transcript.json()["messages"])
    detail = client.get(f"/api/v1/consultations/{consultation_id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["summary"] is None
    assert detail.json()["summary_status"] != "reviewed"


def test_valid_medgemma_response_produces_structured_summary(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert SECRET not in str(request.url)
        body = request.read()
        assert b"google/medgemma-27b-text-it" in body
        return _chat_ok(_summary_json())

    _install_transport(monkeypatch, handler)
    consultation_id, finished = _finish_consultation(client)
    assert finished.status_code == 200, finished.text
    payload = finished.json()
    assert payload["summary_status"] == "generated"
    assert payload["summary_model"] == "google/medgemma-27b-text-it"
    assert payload["summary_provider"]
    assert payload["prompt_version"]
    assert payload["generated_at"]
    assert payload["summary"]["chief_complaint"] == "Headache for three days"
    assert payload["summary"]["overall_discussion_summary"]
    assert payload["summary_error"] is None


def test_summary_http_401_is_authentication_failure(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: httpx.Response(401, text="invalid api key"))
    consultation_id, finished = _finish_consultation(client, "DEMO-401")
    assert finished.status_code == 200, finished.text
    assert finished.json()["summary_error_category"] == "authentication"
    assert "API key" in finished.json()["summary_error"]
    _assert_transcript_kept(client, consultation_id)


def test_summary_http_403_is_authorization_failure(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: httpx.Response(403, text="forbidden"))
    consultation_id, finished = _finish_consultation(client, "DEMO-403")
    assert finished.json()["summary_error_category"] == "authorization"
    _assert_transcript_kept(client, consultation_id)


def test_summary_http_404_is_model_not_found(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: httpx.Response(404, text="model not found"))
    consultation_id, finished = _finish_consultation(client, "DEMO-404")
    assert finished.json()["summary_error_category"] == "model_not_found"
    _assert_transcript_kept(client, consultation_id)


def test_summary_http_429_is_rate_limit(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: httpx.Response(429, headers={"Retry-After": "0"}, text="slow down"))
    consultation_id, finished = _finish_consultation(client, "DEMO-429")
    assert finished.json()["summary_error_category"] == "rate_limit"
    _assert_transcript_kept(client, consultation_id)


def test_summary_http_500_is_endpoint_unavailable(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: httpx.Response(500, text="upstream error"))
    consultation_id, finished = _finish_consultation(client, "DEMO-500")
    assert finished.json()["summary_error_category"] == "endpoint_unavailable"
    _assert_transcript_kept(client, consultation_id)


def test_summary_timeout_is_classified(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("read timed out")

    _install_transport(monkeypatch, handler)
    consultation_id, finished = _finish_consultation(client, "DEMO-TIMEOUT")
    assert finished.json()["summary_error_category"] == "timeout"
    _assert_transcript_kept(client, consultation_id)


def test_summary_malformed_json_is_parsing_failure(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: httpx.Response(200, text="not-json"))
    consultation_id, finished = _finish_consultation(client, "DEMO-BADJSON")
    assert finished.json()["summary_error_category"] == "response_parsing"
    _assert_transcript_kept(client, consultation_id)


def test_summary_empty_response_is_parsing_failure(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: _chat_ok("   "))
    consultation_id, finished = _finish_consultation(client, "DEMO-EMPTY")
    assert finished.json()["summary_error_category"] == "response_parsing"
    _assert_transcript_kept(client, consultation_id)


def test_summary_pydantic_validation_failure(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: _chat_ok('{"chief_complaint":["not-a-string"]}'))
    consultation_id, finished = _finish_consultation(client, "DEMO-VALIDATE")
    assert finished.json()["summary_error_category"] == "validation"
    retry = client.post(f"/api/v1/consultations/{consultation_id}/summary/generate")
    assert retry.status_code == 400
    assert "valid clinical review summary" in retry.json()["detail"]
    _assert_transcript_kept(client, consultation_id)


def test_empty_transcript_does_not_generate_summary(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    consultation_id = client.post("/api/v1/consultations", json={"demo_patient": "DEMO-EMPTY-TX", "language": "en"}).json()["id"]
    generated = client.post(f"/api/v1/consultations/{consultation_id}/summary/generate")
    assert generated.status_code == 400
    assert "transcript is empty" in generated.json()["detail"].lower()
    detail = client.get(f"/api/v1/consultations/{consultation_id}")
    assert detail.json()["summary"] is None
    assert detail.json()["summary_error_category"] == "empty_transcript"


def test_persistence_failure_keeps_transcript(client: TestClient, monkeypatch):
    from app.services import consultation as consult_mod

    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: httpx.Response(500, text="temporary"))
    consultation_id, finished = _finish_consultation(client, "DEMO-PERSIST")
    assert finished.status_code == 200, finished.text
    original = consult_mod._encrypt_json

    def boom(payload):
        if isinstance(payload, dict) and "chief_complaint" in payload:
            raise RuntimeError("disk full")
        return original(payload)

    monkeypatch.setattr(consult_mod, "_encrypt_json", boom)
    _install_transport(monkeypatch, lambda request: _chat_ok(_summary_json()))
    retried = client.post(f"/api/v1/consultations/{consultation_id}/summary/generate")
    assert retried.status_code == 400, retried.text
    assert "could not be saved" in retried.json()["detail"]
    detail = client.get(f"/api/v1/consultations/{consultation_id}")
    assert detail.json()["summary"] is None
    assert detail.json()["summary_error_category"] == "persistence"
    _assert_transcript_kept(client, consultation_id)


def test_retry_updates_status_without_duplicate_summaries(client: TestClient, monkeypatch):
    _enable_summary(client, monkeypatch)
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(500, text="temporary")
        return _chat_ok(_summary_json())

    _install_transport(monkeypatch, handler)
    consultation_id, finished = _finish_consultation(client, "DEMO-RETRY")
    assert finished.json()["summary"] is None
    assert finished.json()["summary_error_category"] == "endpoint_unavailable"
    retried = client.post(f"/api/v1/consultations/{consultation_id}/summary/generate")
    assert retried.status_code == 200, retried.text
    assert retried.json()["summary_status"] == "generated"
    assert retried.json()["summary"]["chief_complaint"] == "Headache for three days"
    again = client.post(f"/api/v1/consultations/{consultation_id}/summary/generate")
    assert again.status_code == 200, again.text
    assert again.json()["summary_status"] == "generated"
    detail = client.get(f"/api/v1/consultations/{consultation_id}")
    assert detail.json()["summary"]["chief_complaint"] == "Headache for three days"
    assert detail.json()["summary_error"] is None
    transcript = client.get(f"/api/v1/consultations/{consultation_id}/transcript")
    assert any(TRANSCRIPT_PHRASE in message["content"] for message in transcript.json()["messages"])


def test_summary_logs_hide_secrets_and_transcript(client: TestClient, monkeypatch, caplog):
    _enable_summary(client, monkeypatch)
    _install_transport(monkeypatch, lambda request: httpx.Response(401, text=f"bad key {SECRET}"))
    with caplog.at_level(logging.INFO):
        consultation_id, finished = _finish_consultation(client, "DEMO-LOGS")
    assert finished.json()["summary_error_category"] == "authentication"
    logged = caplog.text
    assert SECRET not in logged
    assert TRANSCRIPT_PHRASE not in logged
    assert consultation_id in logged
    _assert_transcript_kept(client, consultation_id)


def test_router_model_not_supported_is_not_reported_as_generic_unavailable():
    error = classify_provider_error(
        ProviderError(
            "MedGemma summary returned HTTP 400: The requested model 'google/medgemma-27b-text-it' is not supported by any provider you have enabled.",
            status_code=400,
        )
    )
    assert error.category == "model_not_found"
    assert "unavailable" not in str(error).lower()
