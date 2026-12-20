# Healthcare Voice Assistant POC

A local proof of concept for a healthcare training assistant. PostgreSQL, Qdrant, Redis, the API, and the web app run with Docker Compose. Language models, transcription, speech, and embeddings are hosted APIs that an administrator configures. This build does not run Ollama, Whisper, or a GPU model server.

It is not a clinical decision support product. Do not use it for diagnosis, treatment, or triage, and do not upload real patient information.

## Folder structure

```text
healthcare-ai-poc/
  backend/                 FastAPI, SQLAlchemy, Alembic, provider adapters, tests
    app/api/v1/            HTTP routes
    app/providers/         Vendor catalog and adapters
    app/services/          RAG, chat, voice, usage, encryption-backed provider admin
    alembic/versions/      PostgreSQL migration
  frontend/                React, TypeScript, Vite, Tailwind
  sample-data/             Fictional training documents
  docs/architecture.md     Component diagram, compatibility notes, voice sequence
  docs/api.md              Route summary
  docker-compose.yml       frontend, backend, postgres, qdrant, redis
  .env.example
```

## Start the application

Docker Compose is the supported path. From the repository root:

```powershell
docker compose up --build
```

- Web app: http://localhost:8080
- API docs: http://localhost:8000/docs
- Qdrant: http://localhost:6333

The first boot creates a Fernet key and a JWT secret under the `appdata` volume (`/data/secrets`). Those files stay outside PostgreSQL. Set `ENCRYPTION_KEY` and `JWT_SECRET` in the environment when you want stable secrets of your own. Replacing the key makes previously stored provider credentials unreadable.

Default POC accounts, created only when they do not already exist:

| Email | Role | Password |
| --- | --- | --- |
| admin@northwind-poc.local | admin | `ChangeMe-POC-2026!` |
| operator@northwind-poc.local | operator | `Operator-POC-2026!` |
| viewer@northwind-poc.local | viewer | `Viewer-POC-2026!` |

Override them with `ADMIN_PASSWORD`, `OPERATOR_PASSWORD`, and `VIEWER_PASSWORD` before the first boot. Change them before anyone else uses the machine.

### Local processes, infrastructure in Docker

```powershell
docker compose up postgres qdrant redis -d
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy ..\.env.example .env
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
cd ..\frontend
npm install
npm run dev
```

The Vite dev server proxies `/api` to `http://localhost:8000`.

## Configure a hosted provider

1. Sign in as the administrator.
2. Open **AI providers**.
3. Edit a seeded row, or add an "Other OpenAI-compatible host".
4. Paste the API key. It is encrypted before it is stored. Later responses show only a hint.
5. Choose the model. Use **List models** after the key is saved. Model ids change, and a vendor that exposes chat does not automatically expose speech or embeddings.
6. Mark one row as the default for that capability. Optionally mark a different row as the fallback.
7. On the provider list, turn on **Allow fallback** only if switching hosts is acceptable for that workload. Until then a retryable failure stays on the primary provider and is reported.
8. Enter list prices only when you want an estimate. Empty prices stay "not priced". The dashboard never treats an estimate as an invoice.
9. **Test connection** sends a short non-clinical request and can incur a provider charge.

Suggested starting pair:

- LLM default: Groq chat, model `llama-3.3-70b-versatile` or a model returned by List models.
- LLM fallback: Together chat, after fallback is explicitly allowed.
- Embeddings: Together or Fireworks. Groq is not seeded as an embedding provider.
- Speech-to-text: Groq Whisper, model `whisper-large-v3-turbo`.
- Text-to-speech: Groq Orpheus, model `canopylabs/orpheus-v1-english`, voice `autumn`. Answers longer than 200 characters are split and joined as WAV. Cloudflare MeloTTS is present for the non-OpenAI speech API and was deprecated by Cloudflare on 2026-11-20.

Patient consultation detects English or Tamil automatically. Whisper can auto-detect Tamil when the language field is omitted. Groq Orpheus speaks English only. A Tamil voice is used only when `TTS_TAMIL_MODEL` is configured for a hosted Tamil speech model.

## AI Patient Simulation

Open **AI Patient Simulation**, choose a sample case, start the consultation, and ask questions as the doctor. The hosted default chat model answers as the simulated patient. Hidden case notes, the expected diagnosis, and the evaluation rubric stay on the server. The walkthrough is in `docs/PATIENT_SIMULATION_DEMO.md`.

This module uses the existing default LLM provider. Patient replies are spoken with the configured text-to-speech provider. Voice questions use the configured speech-to-text provider.

## Voice consultation demonstration

The consultation walkthrough is in `docs/VOICE_CONSULTATION_DEMO.md`. Open **Dashboard** or **Patient consultation**, start a voice consultation, speak or type in English or Tamil, end the consultation, then review the original transcript and the English AI-generated draft. The conversational model and the summary model are configured separately. The summary draft is not a diagnosis and not a finalized clinical record.

Hosted speech-to-text and text-to-speech use the existing default STT and TTS providers. The clinical review summary uses the separately configured summary provider. The Hugging Face router does not serve MedGemma, and this account cannot call the Gemma models on that router. The working default summary model is therefore the hosted Groq model `openai/gpt-oss-120b`, using the saved Groq key on the server. To use MedGemma later, set `SUMMARY_MODEL`, `SUMMARY_API_BASE_URL`, and `SUMMARY_API_KEY` to a deployed hosted MedGemma endpoint. If summary generation fails, the transcript is kept and the doctor review screen shows the failure reason and a retry action.

## Sample question

1. Open **Knowledge base** and choose **Load fictional samples**. The importer loads the PDF policy, the DOCX procedure, the TXT FAQ, and the markdown infection-prevention script. It skips a markdown copy when a PDF, DOCX, or TXT with the same name is present, and a second click does not import the same filename again.
2. Wait on **Indexing progress** until the files are indexed. Without an embedding key they use keyword matching and the answer says so.
3. In **Healthcare chat** or **Voice assistant**, ask: `What color is the visitor badge?`
4. The grounded result should mention the amber crane badge and the Oak Training Desk, with the fictional document as the source. Page numbers appear when the extractor has them. PDF text extraction supplies a page. Markdown does not invent one.
5. Ask `What dose should I prescribe?` with no supporting excerpt. The assistant refuses instead of inventing a dose.
6. With speech providers configured, use the microphone, edit the transcript if you want, then play the audio. Playback speed and volume are browser controls. The provider returns a finished file.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
cd ..\frontend
npm test
npm run build
```

Backend tests cover encryption and key redaction, chunking, cost calculation without invented tokens, Orpheus chunking against a mocked HTTP API, Cloudflare's audio response, provider fallback policy, demo-mode labeling, and the rule that citations come from retrieval.

## Known limitations

- Speech and transcription are request/response file APIs. The conversational microphone loop is browser silence detection plus a new recording, not a provider realtime socket.
- Groq Orpheus accepts 200 characters per call. Long answers take several requests. Non-WAV speech cannot be safely concatenated, so those models should stay within one response or the call fails visibly.
- Cloudflare MeloTTS may reject the call on accounts where the deprecated model is gone.
- Keyword matching is not vector search. The response says which one ran.
- Embedding dimensions must stay stable for a collection. Changing models requires re-indexing.
- User recordings are discarded after transcription even if the retention preference is enabled. Generated speech can be kept for the configured number of hours.
- Usage costs are estimates from prices an administrator saved. They are not provider invoices.
- There is no production identity provider, no BAA workflow, and no approval to send protected health information to a model host.
- Redis is wired for a health check. Rate limits in this POC are in-process.

## Recommended next steps

1. Put the deployment behind the organization's identity provider and remove the seeded passwords.
2. Complete a privacy review and a data-processing agreement before any real operational text is sent to a host.
3. Pin model ids and list prices from the current provider consoles, then re-index when the embedding model changes.
4. Add a queue worker if document volumes outgrow in-process indexing.
5. Add a speech model with an explicit Tamil voice only after that model's card confirms the language.
