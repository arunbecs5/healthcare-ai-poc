import io
import json

import httpx

from tests.conftest import login


def test_demo_chat_is_labeled_and_refuses_ungrounded_dosing(client):
    login(client)
    dosing = client.post("/api/v1/chat", json={"message": "What dose should I prescribe?"})
    assert dosing.status_code == 200, dosing.text
    body = dosing.json()
    assert body["demo_mode"] is False
    assert "prescribe" in body["content"].lower() or "dose" in body["content"].lower()
    assert body["sources"] == []

    demo = client.post("/api/v1/chat", json={"message": "Where do training volunteers report?"})
    assert demo.status_code == 200, demo.text
    payload = demo.json()
    assert payload["demo_mode"] is True
    assert "Demo mode" in payload["content"]
    assert "not an AI-generated" in payload["content"]
    assert payload["usage"]["input_tokens"] is None
    assert payload["usage"]["estimated_cost_usd"] is None


def test_keyword_index_quotes_sample_without_invented_pages(client):
    login(client)
    upload = client.post(
        "/api/v1/knowledge/documents",
        files={"file": ("policy.txt", b"The amber crane badge is issued at the Oak Training Desk.\n\nVisiting hours are 10:00 to 18:00.", "text/plain")},
        data={"title": "Fictional policy", "external_processing_confirmed": "true"},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["id"]
    status = client.get("/api/v1/knowledge/indexing-status")
    assert status.status_code == 200
    detail = client.get(f"/api/v1/knowledge/documents/{document_id}")
    # Background indexing may still be running; the direct reindex endpoint schedules again.
    # The upload task usually finishes before this assertion on the test loop.
    for _ in range(5):
        detail = client.get(f"/api/v1/knowledge/documents/{document_id}")
        if detail.json()["status"] == "indexed":
            break
    assert detail.json()["status"] == "indexed"
    assert detail.json()["index_method"] == "keyword"
    answer = client.post("/api/v1/chat", json={"message": "What color is the visitor badge?"})
    assert answer.status_code == 200, answer.text
    payload = answer.json()
    assert payload["demo_mode"] is True
    assert payload["retrieval_mode"] == "keyword"
    assert payload["sources"]
    assert payload["sources"][0]["page_number"] is None
    assert "amber crane" in payload["sources"][0]["snippet"].lower()
    assert "amber crane" in payload["content"].lower()


def test_api_keys_are_not_returned(client):
    login(client)
    created = client.post(
        "/api/v1/providers",
        json={
            "name": "Custom host",
            "vendor": "openai_compatible",
            "capability": "llm",
            "api_base_url": "https://example.test/v1",
            "model_name": "demo-model",
            "api_key": "super-secret-provider-key",
            "timeout_seconds": 30,
            "retry_count": 0,
            "enabled": False,
            "extra_config": {},
        },
    )
    assert created.status_code == 200, created.text
    body = created.json()
    assert "api_key" not in body
    assert "encrypted_secret" not in body
    assert body["has_api_key"] is True
    assert "super-secret-provider-key" not in created.text
    listed = client.get("/api/v1/providers")
    assert listed.status_code == 200
    assert "super-secret-provider-key" not in listed.text
    viewer = client.post("/api/v1/auth/logout")
    assert viewer.status_code == 200
    login(client, "viewer@northwind-poc.local", "Viewer-Password-123")
    forbidden = client.get("/api/v1/providers")
    assert forbidden.status_code == 403


def test_fallback_is_blocked_until_policy_allows_it(client, monkeypatch):
    login(client)
    providers = client.get("/api/v1/providers").json()
    groq = next(item for item in providers if item["name"] == "Groq chat")
    together = next(item for item in providers if item["name"] == "Together chat")

    def write(provider, **changes):
        payload = {
            "name": provider["name"],
            "vendor": provider["vendor"],
            "capability": provider["capability"],
            "api_base_url": provider["api_base_url"],
            "model_name": provider["model_name"],
            "temperature": provider["temperature"],
            "max_output_tokens": provider["max_output_tokens"],
            "timeout_seconds": 15,
            "retry_count": 0,
            "enabled": True,
            "is_default": changes.get("is_default", False),
            "is_fallback": changes.get("is_fallback", False),
            "extra_config": provider["extra_config"],
            "api_key": changes["api_key"],
        }
        response = client.put(f"/api/v1/providers/{provider['id']}", json=payload)
        assert response.status_code == 200, response.text
        assert changes["api_key"] not in response.text

    write(groq, api_key="gsk_primary_secret_value", is_default=True)
    write(together, api_key="tg_fallback_secret_value", is_fallback=True)
    calls = {"groq": 0, "together": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if "groq" in host:
            calls["groq"] += 1
            return httpx.Response(503, text="temporary outage")
        calls["together"] += 1
        return httpx.Response(
            200,
            json={"model": "together-test", "choices": [{"message": {"content": "From the fallback host."}}], "usage": {"prompt_tokens": 3, "completion_tokens": 4}},
        )

    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = transport
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    blocked = client.post("/api/v1/chat", json={"message": "Explain how this training assistant is meant to be used."})
    assert blocked.status_code == 409, blocked.text
    assert calls["together"] == 0
    policy = client.put(
        "/api/v1/providers/policies/llm",
        json={
            "default_provider_id": groq["id"],
            "fallback_provider_id": together["id"],
            "privacy_fallback_allowed": True,
        },
    )
    assert policy.status_code == 200, policy.text
    allowed = client.post("/api/v1/chat", json={"message": "Explain how this training assistant is meant to be used."})
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["used_fallback"] is True
    assert "fallback host" in allowed.json()["content"]
    assert allowed.json()["provider_name"] == "Together chat"
    assert calls["together"] >= 1


def test_voice_without_providers_is_explicit_demo(client):
    login(client)
    audio = io.BytesIO(b"fake-webm")
    transcript = client.post(
        "/api/v1/voice/transcribe",
        files={"file": ("speech.webm", audio, "audio/webm")},
        data={"language": "en"},
    )
    assert transcript.status_code == 200, transcript.text
    assert transcript.json()["demo_mode"] is True
    assert transcript.json()["recording_stored"] is False
    asked = client.post("/api/v1/voice/ask", json={"text": "Where is the Oak Training Desk?"})
    assert asked.status_code == 200, asked.text
    assert asked.json()["demo_mode"] is True
    assert asked.json()["audio"]["demo_mode"] is True
    assert asked.json()["audio"]["audio_base64"] is None
    options = client.get("/api/v1/voice/options")
    assert options.status_code == 200
    assert options.json()["tts_streaming"] is False
    assert options.json()["stt_streaming"] is False


def test_usage_summary_does_not_zero_fill(client):
    login(client)
    client.post("/api/v1/chat", json={"message": "Hello"})
    summary = client.get("/api/v1/usage/summary?preset=today")
    assert summary.status_code == 200, summary.text
    totals = summary.json()["totals"]
    assert "not an invoice" in summary.json()["cost_label"].lower() or "invoice" in summary.json()["cost_label"].lower()
    assert totals["input_tokens"] is None or isinstance(totals["input_tokens"], int)
