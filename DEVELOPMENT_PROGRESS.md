# Development progress

Tamil and English auto-detected patient consultation. Existing chat, voice assistant, knowledge, and provider screens stay in place.

## Phase 1 — Codebase analysis

Done. See `EXISTING_POC_ANALYSIS.md` and `POC_MENU_MAPPING.md`. The consultation start, speech-to-text request, and interview prompt were English-only. Message metadata and Noto Sans Tamil were already available.

## Phase 2 — Language detection

Done. Hosted speech-to-text can auto-detect language. The backend stores the detected language, keeps confidence null when the provider does not return it, and does not switch language on a single ambiguous word.

## Phase 3 — AI orchestrator

Done. The interview prompt receives detected language, preferred language, previous language, and a language-switch flag. Tamil replies use conversational Tamil. English replies stay in simple English.

## Phase 4 — TTS integration

Done for the available hosted voices. English consultation replies use the configured English voice. Groq Orpheus is English-only. Tamil speech is used only when `TTS_TAMIL_MODEL` is configured. Otherwise the Tamil question remains on screen.

## Phase 5 — Transcript and database

Done. Consultation language preference and detection metadata are stored. Original Tamil and Tanglish transcripts stay in the message text and metadata. Migration `006_consultation_language` adds the new consultation columns.

## Phase 6 — Clinical review summary

Done. The summary model interprets Tamil and mixed transcripts and writes the doctor-facing draft in English by default. The original transcript is kept if summary generation fails.

## Phase 7 — UI

Done. The existing consultation screen shows language detection state, original-script transcripts, and speaking indicators. There is no language dropdown.

## Phase 8 — Testing

Done. Automated tests cover language detection, Tamil and English consultations, mixed speech, language switching, transcript persistence, and English summaries from Tamil transcripts. Live checks confirmed English speech-to-text auto-detection, Tamil transcription of a longer hosted clip, Tamil interview replies, language switching, and an English doctor-facing summary. Groq Orpheus still speaks English only, so Tamil questions stay on screen unless a hosted Tamil voice is configured. A one-word Tamil clip was transcribed by Whisper into the wrong script; longer Tamil speech was transcribed in Tamil script.
