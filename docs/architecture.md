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

## Request flow, start to end

A question enters as typed chat or as a finished recording. Local safety checks run before any model call. Retrieval runs only when the turn asks for it. Excerpts stay on the answer only when the written reply uses them.

```mermaid
flowchart TD
  login["Sign in. The browser keeps a session cookie"]
  entry{"Chat or voice"}
  record["Browser records one complete audio file"]
  stt["Speech-to-text provider returns a transcript"]
  typed["Typed message"]
  saved["Save the question in PostgreSQL"]

  emergency{"Emergency wording"}
  localEmergency["Local emergency reply. No model call"]
  smalltalk{"Greeting or small talk"}
  localSmall["Local short reply. No model call"]

  retrieve{"Retrieval is on"}
  embedKey{"An embedding provider has an API key"}
  vector["Embed the question and search Qdrant"]
  keyword["Score indexed chunks by keyword overlap"]
  prescribe{"Asks for a dose and no excerpts were found"}
  refusal["Local refusal. The proof of concept does not prescribe"]

  llmKey{"The default language model has an API key"}
  demo["Demo reply quotes excerpts and says the text is not from a model"]
  model["Hosted language model writes the answer"]
  clinical{"Clinical question"}
  education["Prefix a general-education notice"]
  match{"The answer uses the question terms that appear in an excerpt"}
  hide["Hide the excerpts and the keyword-matching note"]
  keep["Keep the matching excerpts"]

  stored["Store the answer, sources, tokens, and cost"]
  speak{"The turn should be spoken"}
  tts["Text-to-speech provider returns one audio file"]
  shown["Browser shows the written answer and can play the audio"]

  login --> entry
  entry -->|Voice| record --> stt --> saved
  entry -->|Chat| typed --> saved
  saved --> emergency
  emergency -->|Yes| localEmergency --> stored
  emergency -->|No| smalltalk
  smalltalk -->|Yes| localSmall --> stored
  smalltalk -->|No| retrieve
  retrieve -->|No| prescribe
  retrieve -->|Yes| embedKey
  embedKey -->|Yes| vector --> prescribe
  embedKey -->|No| keyword --> prescribe
  prescribe -->|Yes| refusal --> stored
  prescribe -->|No| llmKey
  llmKey -->|No| demo --> stored
  llmKey -->|Yes| model --> clinical
  clinical -->|Yes| education --> match
  clinical -->|No| match
  match -->|No| hide --> stored
  match -->|Yes| keep --> stored
  stored --> speak
  speak -->|Voice, or chat after a model answer| tts --> shown
  speak -->|No speech provider, or speech is not requested| shown
```

Indexed documents are the other half of that path. An administrator uploads a fictional file, the API extracts text, and each chunk is stored in PostgreSQL. With an embedding key, the same chunks are embedded and written to Qdrant. Without one, later questions use the keyword index only.

```mermaid
flowchart LR
  upload["Upload a fictional document"]
  extract["Extract text and split it into chunks"]
  postgres["Store the document and chunks in PostgreSQL"]
  hasKey{"Embedding key selected"}
  qdrant["Embed each chunk and store vectors in Qdrant"]
  keywordReady["Leave the document on the keyword index"]

  upload --> extract --> postgres --> hasKey
  hasKey -->|Yes| qdrant
  hasKey -->|No| keywordReady
```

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

Emergency phrasing is answered locally and is not sent to a model. A request for a dose, with no retrieved excerpts, is refused locally. Other clinical questions go to the hosted model with a general-education notice. The model must not diagnose, interpret an image, or name a medicine or a dose. Demo mode, used when no LLM key is enabled, quotes indexed excerpts and states that the text was not written by a model.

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
  API->>LLM: Question, history, and any excerpts
  LLM-->>API: Answer text
  API->>TTS: Full answer text
  TTS-->>API: Complete audio file
  API-->>Browser: Transcript, answer, citations, audio URL
```
