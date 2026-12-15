from __future__ import annotations


class ProviderError(Exception):
    def __init__(
        self,
        message: str,
        *,
        retryable: bool = False,
        status_code: int | None = None,
        provider_name: str | None = None,
    ) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code
        self.provider_name = provider_name


class CapabilityNotSupported(ProviderError):
    def __init__(self, message: str, *, provider_name: str | None = None) -> None:
        super().__init__(message, retryable=False, provider_name=provider_name)


class FallbackNotPermitted(ProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, retryable=False)
