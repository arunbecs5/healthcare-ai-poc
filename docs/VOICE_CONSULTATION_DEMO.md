# Voice consultation demonstration

This demonstration collects what a patient reports so a doctor can review it. It is not a diagnosis tool, not a prescription tool, and not a clinically validated interview. Patients may speak English or Tamil. The language is detected automatically.

Use synthetic details only.

## Setup

1. Start the existing stack with `docker compose up --build`.
2. Sign in at http://localhost:8080 as `admin@northwind-poc.local`.
3. Confirm hosted speech-to-text, text-to-speech, and conversational language model defaults under **AI providers**.
4. Confirm the **summary** capability points at the working Groq summary provider. API keys stay on the server.
5. Do not start a local model container.
6. Groq Whisper can transcribe Tamil. Groq Orpheus speaks English only. Tamil spoken replies need `TTS_TAMIL_MODEL` and a hosted Tamil voice. Until that is configured, Tamil questions stay on screen.

## Walkthrough

1. Open **Dashboard**. Counts and the recent list come from stored consultations.
2. Choose **Start voice consultation**. Do not select a language.
3. Enter a demo identity such as `DEMO-001`.
4. Allow the microphone and speak one health concern in English or Tamil, or type it if needed.
5. Confirm the detected language on the interview screen. The transcript stays in the original script.
6. Read or hear the follow-up question and answer for several turns. English replies can be spoken by the configured English voice.
7. Pause and resume if you want to check that state.
8. Choose **End consultation**.
9. Open the doctor review screen. The original transcript is on the left and the English clinical review summary is on the right.
10. If summary generation fails, read the specific error on the doctor review screen and use **Retry summary generation**. The transcript remains available. The default summary model is the working Groq model. A deployed MedGemma endpoint can be configured later with `SUMMARY_API_BASE_URL`.
11. Edit a summary field, save the draft, and mark it reviewed.

## Safety note

Warning phrases are demonstration rules, including a few Tamil phrases. They are not a clinician-approved triage protocol. If a warning appears, use local emergency services. This POC cannot assess an emergency.
