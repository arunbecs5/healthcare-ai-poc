# HTTP API

Interactive schemas are served at `/docs` when the API is running. All routes below are under `/api/v1`.

Authentication is an HttpOnly cookie named `hva_session`. Send `credentials: include` from the browser. A `Bearer` token is also accepted for tests.

## Auth

- `POST /auth/login`
- `POST /auth/logout`
- `GET /auth/me`

Roles are `admin`, `operator`, and `viewer`.

## Providers

- `GET /providers`
- `POST /providers`
- `PUT /providers/{id}`
- `DELETE /providers/{id}`
- `POST /providers/{id}/test`
- `GET /providers/{id}/models`
- `GET /providers/vendors`
- `GET /providers/policies`
- `PUT /providers/policies/{capability}`

Responses include `has_api_key` and `api_key_hint`. They do not include the key or the encrypted ciphertext.

## Knowledge

- `POST /knowledge/documents` multipart upload. Requires `external_processing_confirmed=true`.
- `POST /knowledge/documents/import-samples`
- `GET /knowledge/documents`
- `GET /knowledge/documents/{id}`
- `DELETE /knowledge/documents/{id}`
- `POST /knowledge/documents/{id}/reindex`
- `GET /knowledge/indexing-status`

## Chat and history

- `POST /chat`
- `POST /chat/stream` server-sent events: `meta`, `sources`, `token`, `done`, `error`
- `GET /conversations`
- `GET /conversations/{id}`
- `DELETE /conversations/{id}`

Source lists contain only retrieved chunks. The model cannot add a citation by mentioning a number that was not retrieved.

## Voice

- `GET /voice/options`
- `POST /voice/transcribe` multipart audio. The recording is not stored.
- `POST /voice/synthesize`
- `POST /voice/ask`
- `GET /voice/audio/{id}` generated speech only, until its retention time.

`streaming` is false on speech responses. That field means the provider returned a complete file.

## AI Patient Simulation

- `GET /patient-simulation/cases`
- `GET /patient-simulation/cases/{id}`
- `GET /patient-simulation/sessions`
- `POST /patient-simulation/sessions`
- `GET /patient-simulation/sessions/{id}`
- `GET /patient-simulation/sessions/{id}/history`
- `POST /patient-simulation/sessions/{id}/start`
- `POST /patient-simulation/sessions/{id}/messages`
- `POST /patient-simulation/sessions/{id}/voice-turn`
- `POST /patient-simulation/sessions/{id}/end`
- `POST /patient-simulation/sessions/{id}/reset`

Case and session responses include only doctor-visible fields. Hidden case context, expected diagnosis, and the evaluation rubric are not returned.

## Usage and settings

- `GET /usage/summary?preset=today|7d|30d|custom&start=&end=`
- `GET /usage/providers`
- `GET /usage/logs`
- `GET /settings`
- `PUT /settings`

Token totals and costs are null when the provider did not return usage or no list price is configured. The UI prints that as "Not reported" or "Not priced".

## Health

- `GET /health` checks PostgreSQL, Qdrant, and Redis when configured. It does not call a model.
