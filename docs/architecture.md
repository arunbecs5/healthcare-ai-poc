# Architecture

This proof of concept keeps application services local and sends model inference to hosted APIs selected by an administrator.

```mermaid
flowchart LR
  browser[React voice and chat UI]
  api[FastAPI gateway]
  pg[(PostgreSQL)]
  qd[(Qdrant)]
  redis[(Redis optional)]
  groq[Groq]
  together[Together AI]
  hf[Hugging Face router]
  openrouter[OpenRouter]
  fireworks[Fireworks AI]
  cloudflare[Cloudflare Workers AI]

  browser --> api
  api --> pg
  api --> qd
  api --> redis
  api --> groq
  api --> together
  api --> hf
  api --> openrouter
  api --> fireworks
  api --> cloudflare
```

Business code asks the gateway for a capability: `llm`, `stt`, `tts`, or `embedding`. The gateway loads the default provider for that capability, decrypts the key in memory, and calls the matching adapter. It does not branch on a vendor name inside chat or retrieval.

## Compatibility decisions

These differences are handled in adapters, not by pretending every host has the same API.

| Topic | What the POC does |
| --- | --- |
| Groq Orpheus | `POST /audio/speech`, WAV only, 200 characters per call. Longer answers are split and the WAV parts are concatenated. |
| Groq Whisper | `POST /audio/transcriptions` with a complete file. Duration is stored only when the provider returns it. |
| Groq embeddings | Not seeded. The public production capability set used here is chat, Whisper, and Orpheus. |
| Together and Fireworks | Chat and embeddings through their OpenAI-compatible base URLs. Speech is not assumed. |
| Hugging Face router | Chat, embeddings, transcription, and speech exist on `https://router.huggingface.co/v1`, but only for models that provider actually serves. |
| OpenRouter | Same OpenAI-compatible shape, with `HTTP-Referer` and `X-Title`. Modality still depends on the model. |
| Cloudflare | Not OpenAI-compatible. TTS is `POST /accounts/{account_id}/ai/run/{model}` and returns base64 MP3. MeloTTS was deprecated on 2026-11-20. |
| Streaming speech | None of the wired speech providers expose token-level audio streaming. The UI says so. |
| Vector size | The Qdrant collection name includes the embedding dimension. A dimension change marks older documents for re-index instead of mixing vectors. |

## Fallback

A retryable failure (timeout, 408, 429, 500, 502, 503, 504) is retried on the primary provider. After those retries, the gateway can call the fallback provider only when `privacy_fallback_allowed` is true for that capability. The usage log records the failure and the provider that produced the final answer. A stream that already emitted text does not continue on another provider.

## Safety boundary

Emergency phrasing is answered locally and is not sent to a model. Clinical questions with no retrieved excerpts are refused instead of being answered from model memory. Demo mode, used when no LLM key is enabled, quotes indexed excerpts and states that the text was not written by a model.

```mermaid
sequenceDiagram
  participant Browser
  participant API
  participant STT as STT provider
  participant Qdrant
  participant LLM as LLM provider
  participant TTS as TTS provider

  Browser->>API: Complete audio recording
  API->>STT: Transcribe file
  STT-->>API: Transcript
  API->>Qdrant: Similarity search when embeddings exist
  Qdrant-->>API: Chunk ids and scores
  API->>LLM: Prompt limited to those excerpts
  LLM-->>API: Answer text
  API->>TTS: Full answer text
  TTS-->>API: Complete audio file
  API-->>Browser: Transcript, answer, citations, audio URL
```
