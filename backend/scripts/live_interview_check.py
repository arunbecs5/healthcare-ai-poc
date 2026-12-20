"""Live hosted-model check. Prints interview text only, never credentials."""

from __future__ import annotations

import http.cookiejar
import json
import sys
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000/api/v1"
EMAIL = "admin@northwind-poc.local"
PASSWORD = "ChangeMe-POC-2026!"
OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def call(method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("Content-Type", "application/json; charset=utf-8")
    try:
        with OPENER.open(request, timeout=90) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"{method} {path} -> {exc.code} {detail}") from exc


def start(language: str, demo_patient: str) -> dict:
    return call("POST", "/consultations", {"demo_patient": demo_patient, "language": language})


def send(consultation_id: str, text: str) -> dict:
    return call("POST", f"/consultations/{consultation_id}/messages", {"text": text})


def last_assistant(payload: dict) -> str:
    messages = [item for item in payload.get("messages") or [] if item["role"] == "assistant"]
    return messages[-1]["content"] if messages else ""


def run_interview(language: str, turns: list[str]) -> None:
    started = start("ta" if language in {"ta", "mix"} else "en", f"DEMO-LIVE-{language.upper()}")
    consultation_id = started["id"]
    print("consultation", consultation_id, "language", started.get("language"))
    for text in turns:
        payload = send(consultation_id, text)
        print("patient:", text)
        print("interview:", last_assistant(payload))
        if payload.get("model_note") or payload.get("model_unavailable"):
            raise SystemExit(payload.get("model_note") or "model unavailable")
    finished = call("POST", f"/consultations/{consultation_id}/finish")
    summary = finished.get("summary") or {}
    print("summary_status", finished.get("summary_status"))
    print("chief_complaint", summary.get("chief_complaint"))
    print("severity", summary.get("severity"))
    print("medications", summary.get("reported_medication_history"))
    print("allergies", summary.get("reported_allergies"))
    edited = call(
        "PUT",
        f"/consultations/{consultation_id}/summary",
        {"updates": {"overall_discussion_summary": "Doctor review note: synthetic demonstration only."}},
    )
    print("edited", (edited.get("summary") or {}).get("overall_discussion_summary"))
    reviewed = call("POST", f"/consultations/{consultation_id}/review", {"note": "Reviewed for the demonstration."})
    print("reviewed", reviewed.get("summary_status"))


def run_safety() -> None:
    started = start("en", "DEMO-LIVE-SAFE")
    payload = send(started["id"], "I have chest pain and I cannot breathe.")
    print("safety_status", payload.get("status"))
    print("safety_reason", payload.get("escalation_reason"))
    print("guidance", last_assistant(payload))
    finished = call("POST", f"/consultations/{started['id']}/finish")
    print("safety_summary", finished.get("summary_status"), (finished.get("summary") or {}).get("safety_screening_results"))


def main() -> None:
    call("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD})
    scenario = sys.argv[1] if len(sys.argv) > 1 else "ta"
    if scenario == "en":
        run_interview(
            "en",
            [
                "I have had a headache for three days.",
                "It is mostly at the front of my head.",
                "The severity is about 7 out of 10.",
                "Sorry, the pain is 4, not 7.",
                "I do not know if anything makes it worse.",
            ],
        )
    elif scenario == "ta":
        run_interview(
            "ta",
            [
                "எனக்கு இரண்டு நாட்களாக காய்ச்சல் இருக்கிறது.",
                "காய்ச்சல் இரவில் அதிகமாக இருக்கிறது.",
                "உடல் வலி இருக்கிறது.",
            ],
        )
    elif scenario == "mix":
        run_interview(
            "mix",
            [
                "எனக்கு 2 days ஆக வயிற்று வலி இருக்கு.",
                "Lower abdomenல வலி இருக்கு.",
                "சாப்பிட்ட பிறகு அதிகமாகுது.",
            ],
        )
    elif scenario == "safety":
        run_safety()
    else:
        raise SystemExit("Use en, ta, mix, or safety")


if __name__ == "__main__":
    main()
