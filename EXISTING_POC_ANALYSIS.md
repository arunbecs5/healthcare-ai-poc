# Existing POC analysis

This note records the Healthcare AI POC before the Tamil and English auto-detect consultation work. The new work extends the current application. It does not replace it.

## Current architecture

The application is a React and TypeScript frontend, a FastAPI backend, PostgreSQL, Qdrant, and Redis. Docker Compose runs those services only. Speech, language, and embedding calls go to hosted providers. API keys are encrypted on the server and are not returned to the browser.

Signed-in roles are admin, operator, and viewer. The sidebar already contains Dashboard, Healthcare chat, Voice assistant, Patient consultation, Conversation history, Knowledge base, AI providers, Usage, and System settings.

## What already works

- Login, roles, audit logging, and encrypted provider credentials
- Hosted provider gateway with default and explicit fallback selection
- Healthcare chat and the existing voice assistant, including hosted speech-to-text and text-to-speech
- Knowledge upload, indexing, and retrieval
- Patient consultation with a persistent transcript, deterministic warning phrases, pause, resume, and a doctor review screen
- Dashboard counts and a recent consultation list backed by PostgreSQL
- English voice consultation, hosted interview questions, and a separately configured summary model

## What this language work reuses

- Dashboard, Patient consultation, interview, and summary routes
- Existing consultation tables, encrypted messages, `consultation.language`, and message `extra_metadata`
- Existing hosted speech-to-text and text-to-speech gateway
- Existing interview orchestrator, safety phrases, and summary schema
- Noto Sans Tamil already loaded by the frontend
- Existing Docker Compose services

## What this language work changes

- Consultation start no longer forces an English-only interview
- Hosted speech-to-text omits a hardcoded language so Whisper can auto-detect English or Tamil
- Language detection uses provider metadata first, then Tamil script, Tanglish markers, and the previous consultation language
- The interview continues in the detected or preferred language
- Original Tamil and Tanglish transcripts are stored without script conversion
- English spoken replies use the configured hosted English voice
- Doctor-facing summaries stay in English by default, including when the consultation was in Tamil

## Hosted provider findings

Groq Whisper `whisper-large-v3-turbo` is the enabled speech-to-text model and lists Tamil among Whisper languages. The consultation path previously sent `language=en`, which blocked automatic detection.

Groq Orpheus `canopylabs/orpheus-v1-english` is the enabled text-to-speech model. Groq currently hosts English and Arabic Orpheus models only. A Tamil text request can still return audio bytes from the English model, but that is not Tamil speech. Tamil spoken replies therefore need an explicitly configured hosted Tamil voice through `TTS_TAMIL_MODEL` and, if needed, `TTS_TAMIL_API_BASE_URL` and `TTS_TAMIL_API_KEY`. Until that is set, the Tamil question stays on screen.

The saved Hugging Face token cannot call Inference Providers for Tamil speech models. No local Whisper, local Tamil TTS, or local translation model is added.

The working summary model remains the hosted Groq summary provider unless a deployed MedGemma endpoint is configured. The summary prompt tells that model to interpret Tamil and Tanglish accurately and to write the doctor-facing draft in English.

## Out of scope

No new application, no separate Tamil consultation menu, no manual language dropdown, no local model server, and no patient registration, appointments, billing, prescribing, or full medical record.
