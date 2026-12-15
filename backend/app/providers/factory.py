from __future__ import annotations

import httpx

from app.providers.catalog import VendorSpec, get_vendor
from app.providers.cloudflare import CloudflareTTSAdapter
from app.providers.openai_compat import OpenAICompatibleAdapter
from app.providers.types import RuntimeConfig


def build_adapter(config: RuntimeConfig, transport: httpx.AsyncBaseTransport | None = None):
    spec: VendorSpec = get_vendor(config.vendor)
    if config.vendor == "cloudflare":
        return CloudflareTTSAdapter(config, spec, transport=transport)
    return OpenAICompatibleAdapter(config, spec, transport=transport)
