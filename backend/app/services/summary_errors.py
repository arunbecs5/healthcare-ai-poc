"""Classify hosted summary failures without exposing transcripts or secrets."""

from __future__ import annotations

from app.core.encryption import redact
from app.providers.errors import ProviderError

MESSAGES = {
    "missing_configuration": (
        "The hosted MedGemma summary endpoint is not configured. "
        "The transcript was kept. Set the summary endpoint and API key on the server, then retry."
    ),
    "authentication": (
        "The hosted MedGemma summary endpoint rejected the API key. "
        "The transcript was kept. Update the server-side summary key and retry."
    ),
    "authorization": (
        "The hosted MedGemma summary endpoint refused this request. "
        "The transcript was kept. Check that the key can call the configured MedGemma model."
    ),
    "endpoint_unavailable": (
        "The hosted MedGemma summary endpoint could not be reached. "
        "The transcript was kept. Retry after the endpoint is available."
    ),
    "model_not_found": (
        "The configured MedGemma model is not available on the hosted endpoint. "
        "The Hugging Face Inference Providers router does not currently serve this MedGemma model. "
        "Set SUMMARY_API_BASE_URL to a deployed hosted MedGemma endpoint, then retry. "
        "The transcript was kept."
    ),
    "invalid_request": (
        "The hosted MedGemma summary endpoint rejected the request format. "
        "The transcript was kept."
    ),
    "rate_limit": (
        "The hosted MedGemma summary endpoint is rate limited. "
        "The transcript was kept. Retry after a short wait."
    ),
    "timeout": (
        "The hosted MedGemma summary request timed out. "
        "The transcript was kept. Retry summary generation."
    ),
    "response_parsing": (
        "The hosted MedGemma summary endpoint returned a response that could not be read. "
        "The transcript was kept. Retry summary generation."
    ),
    "validation": (
        "The hosted MedGemma model did not return a valid clinical review summary. "
        "The transcript was kept. Retry summary generation."
    ),
    "empty_transcript": (
        "The consultation transcript is empty, so a summary was not generated."
    ),
    "persistence": (
        "The summary was generated, but it could not be saved. "
        "The transcript was kept. Retry summary generation."
    ),
}


class SummaryGenerationError(ValueError):
    def __init__(self, category: str, message: str | None = None) -> None:
        self.category = category
        super().__init__(message or MESSAGES.get(category) or MESSAGES["endpoint_unavailable"])


def classify_provider_error(exc: Exception) -> SummaryGenerationError:
    status = getattr(exc, "status_code", None)
    text = redact(str(exc)).lower()
    if isinstance(exc, ProviderError) and "timed out" in text:
        return SummaryGenerationError("timeout")
    if status in {401}:
        return SummaryGenerationError("authentication")
    if status in {403}:
        return SummaryGenerationError("authorization")
    if status in {404} or "model_not_supported" in text or "not supported by any provider" in text or "model_not_found" in text:
        return SummaryGenerationError("model_not_found")
    if status == 429:
        return SummaryGenerationError("rate_limit")
    if status == 400:
        return SummaryGenerationError("invalid_request")
    if (
        "did not include text" in text
        or "returned no choices" in text
        or "could not be read" in text
        or "empty response" in text
    ):
        return SummaryGenerationError("response_parsing")
    if status is not None and status >= 500:
        return SummaryGenerationError("endpoint_unavailable")
    if isinstance(exc, ProviderError) and exc.retryable:
        return SummaryGenerationError("endpoint_unavailable")
    return SummaryGenerationError("endpoint_unavailable")
